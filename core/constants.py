APP_NAME = "AudiCalPro"
ORG_NAME = "Kelompok 212"

# Air-conduction test frequencies of a standard diagnostic audiometer on the market
# (125 Hz - 8 kHz, octaves plus the half-octaves 750, 1500, 3000 and 6000 Hz).
IEC_FREQUENCIES = [
    125,
    250,
    500,
    750,
    1000,
    1500,
    2000,
    3000,
    4000,
    6000,
    8000
]

# Test plan (dial settings in dB HL; expected coupler level = HL + RETSPL, ISO 389-1):
# 1. Output level: every frequency at the reference setting, or at the audiometer's
#    maximum output if that is lower.
# 2. Hearing level control linearity: 1 kHz in 5 dB steps from 20 dB HL to the maximum
#    output (lower settings drown in the coupler/room noise).
# Frequency accuracy and THD are judged at every measured point.
OUTPUT_TEST_LEVEL_DB = 70
LINEARITY_FREQUENCY = 1000
LINEARITY_START_DB = 20
LINEARITY_STEP_DB = 5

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
# A quantity measured at a point where the standard does not judge it (shown for information).
NOT_JUDGED = "—"
