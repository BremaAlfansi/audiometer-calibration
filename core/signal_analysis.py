import math
import numpy as np
from scipy.signal import windows
from scipy.fft import rfft, rfftfreq

from core.constants import MIN_TONE_FREQUENCY_HZ
from core.standards import THD_MAX_HARMONIC_HZ

# Standard octave-band centres covering the audiometric range (ISO 266).
OCTAVE_BAND_CENTRES = [125, 250, 500, 1000, 2000, 4000, 8000]


def octave_band_of(frequency):
    """Centre of the octave band (fc/sqrt(2) .. fc*sqrt(2)) that contains `frequency`."""
    for centre in OCTAVE_BAND_CENTRES:
        if centre / np.sqrt(2) <= frequency < centre * np.sqrt(2):
            return centre
    return None


class SignalAnalyzer:
    def analyze(self, signal, sample_rate):
        signal = signal - np.mean(signal)

        window = windows.hann(len(signal))
        windowed = signal * window

        spectrum = np.abs(rfft(windowed))
        frequencies = rfftfreq(len(signal), 1 / sample_rate)

        # Ignore DC / sub-audio bins: room rumble there is not a test tone.
        first_idx = int(np.searchsorted(frequencies, MIN_TONE_FREQUENCY_HZ))
        peak_idx = int(np.argmax(spectrum[first_idx:])) + first_idx
        fundamental_freq = self.interpolated_peak(spectrum, frequencies, peak_idx)

        # A pure tone stands far above the median of the spectrum; broadband noise does not.
        median = max(float(np.median(spectrum[first_idx:])), 1e-12)
        prominence_db = 20 * np.log10(max(spectrum[peak_idx], 1e-12) / median)

        rms = np.sqrt(np.mean(signal ** 2))
        db = 20 * np.log10(max(rms, 1e-12))

        thd = self.calculate_thd(spectrum, frequencies, fundamental_freq)
        noise = self.noise_floor(spectrum)
        octave_bands = self.octave_band_levels(spectrum, frequencies, window)

        # Plain Python floats: audio arrives as float32, and sqlite3 stores NumPy
        # scalars as raw bytes instead of numbers.
        return {
            "frequency": float(fundamental_freq),
            "db": float(db),
            "thd": float(thd),
            "noise": float(noise),
            "prominence_db": float(prominence_db),
            "octave_bands": octave_bands,
            "frequencies": frequencies,
            "spectrum": spectrum
        }

    @staticmethod
    def octave_band_levels(spectrum, frequencies, window):
        """Level per 1-octave band (dB, same scale as the raw level), centre -> dB.

        A band spans fc/sqrt(2) .. fc*sqrt(2). Band power comes from the windowed
        one-sided spectrum (Parseval), so a pure tone's band level equals its RMS level.
        """
        power_scale = 2.0 / (len(window) * np.sum(window ** 2))
        power = spectrum ** 2 * power_scale

        levels = {}
        for centre in OCTAVE_BAND_CENTRES:
            in_band = (frequencies >= centre / np.sqrt(2)) & (frequencies < centre * np.sqrt(2))
            band_power = float(np.sum(power[in_band]))
            levels[centre] = float(10 * np.log10(max(band_power, 1e-24)))
        return levels

    @staticmethod
    def interpolated_peak(spectrum, frequencies, idx):
        """Refine the peak between FFT bins (parabola on log magnitude).

        The bins are 2 Hz apart, but 125 Hz +/-1 % only allows +/-1.25 Hz.
        """
        if idx <= 0 or idx >= len(spectrum) - 1:
            return frequencies[idx]

        a, b, c = np.log(np.maximum(spectrum[idx - 1:idx + 2], 1e-12))
        denominator = a - 2 * b + c
        offset = 0.5 * (a - c) / denominator if denominator != 0 else 0.0
        bin_width = frequencies[1] - frequencies[0]
        return frequencies[idx] + offset * bin_width

    # Hann window: a tone's energy lies within ±2 bins of its frequency.
    THD_LOBE_BINS = 2
    # Background around each harmonic: bins 4..12 away on both sides (median, robust to tones).
    THD_BACKGROUND_BINS = (4, 12)

    def calculate_thd(self, spectrum, frequencies, fundamental_freq):
        """Total harmonic distortion in %, IEC 60645-1:2017 13.5 / IEC 60268-3: RMS of all
        harmonics up to 16 kHz (and below Nyquist) relative to the fundamental.

        Each harmonic is located at k × the interpolated fundamental (not k × the peak bin,
        which drifts by k × the bin offset) and its energy is summed over the window's main
        lobe. The background noise in those bins is estimated from the neighbouring bins and
        subtracted, so the many high harmonics of a low tone do not add up room noise."""
        if len(frequencies) < 2 or fundamental_freq <= 0:
            return 0.0
        power = np.asarray(spectrum, dtype=float) ** 2
        bin_width = frequencies[1] - frequencies[0]
        lobe, (near, far) = self.THD_LOBE_BINS, self.THD_BACKGROUND_BINS
        # Keep the background bins clear of the neighbouring harmonics' lobes.
        far = min(far, int(fundamental_freq / bin_width) - lobe - 1)

        def tone_power(frequency):
            idx = int(round(frequency / bin_width))
            lo, hi = max(idx - lobe, 0), min(idx + lobe + 1, len(power))
            neighbours = np.concatenate([power[max(idx - far, 0):max(idx - near + 1, 0)],
                                         power[idx + near:idx + far + 1]]) if far >= near else []
            background = float(np.median(neighbours)) if len(neighbours) else 0.0
            return max(float(np.sum(power[lo:hi])) - background * (hi - lo), 0.0)

        fundamental = tone_power(fundamental_freq)
        if fundamental <= 0:
            return 0.0

        top = min(THD_MAX_HARMONIC_HZ, frequencies[-1] - (lobe + 1) * bin_width)
        harmonic_power = 0.0
        k = 2
        while k * fundamental_freq <= top:
            harmonic_power += tone_power(k * fundamental_freq)
            k += 1
        return math.sqrt(harmonic_power / fundamental) * 100

    def noise_floor(self, spectrum):
        return np.mean(spectrum)