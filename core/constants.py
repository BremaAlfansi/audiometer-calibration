APP_NAME = "AudiCalPro"
ORG_NAME = "Kelompok 212"

# Pure-tone test plan: every (frequency, level) pair is one verification point.
# The report flags any pair that has no saved result.
IEC_FREQUENCIES = [
    125,
    250,
    500,
    1000,
    2000,
    4000,
    8000
]

# Audiometer dial settings in dB HL. The expected sound pressure level in the coupler
# is HL + RETSPL (ISO 389-1), see core/standards.py.
TEST_LEVELS_DB = [
    20,
    40,
    60,
    80,
    100
]

# Calibration is done once at the reference frequency with an acoustic calibrator
# (typically 94 dB or 114 dB SPL at 1 kHz). Other frequencies use that gain plus a
# manually entered microphone frequency-response correction relative to 1 kHz.
REFERENCE_FREQUENCY = 1000
CALIBRATOR_LEVELS_DB = [94.0, 114.0]

DEFAULT_SAMPLE_RATE = 48000
DEFAULT_BLOCK_SIZE = 4096

# Calibration has no tolerance: measured must equal reference once both are
# rounded to this resolution (0.1 dB = the precision shown on screen).
# Measurement acceptance limits and uncertainties live in core/standards.py.
LEVEL_RESOLUTION_DB = 0.1

# "Tone detected" needs all three: loud enough, above the sub-audio range,
# and a spectral peak standing clearly above the noise (a pure tone, not room noise).
MIN_SIGNAL_DB = -80.0
MIN_TONE_FREQUENCY_HZ = 50.0
MIN_TONE_PROMINENCE_DB = 30.0

PASS = "PASS"
FAIL = "FAIL"
