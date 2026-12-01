"""Stage exit codes shared by every subprocess stage (CONTRACTS.md C§2)."""

OK = 0
USAGE = 2                  # bad CLI args, nothing to check
BLENDER_PYTHON_ERROR = 3   # Blender --python-exit-code: uncaught exception in blender_engine
INVALID_INPUT = 65         # plan or input fails validation; licence PENDING
INVALID_PLAN = INVALID_INPUT  # older name, same code
QC_FAIL = 66               # a QC check failed or was INCOMPLETE
INTERNAL = 70              # uncaught orchestrator exception
TRANSIENT = 75             # timeout, OOM, network, quota: back off and retry
CONFIG = 78                # missing/wrong binary or version, ffmpeg filter missing, sha256 mismatch


class StageError(RuntimeError):
    """A stage failed. `code` is one of the constants above."""

    def __init__(self, message: str, code: int = INTERNAL, log_path=None):
        super().__init__(message)
        self.code = code
        self.log_path = log_path


# Codes a Blender script may return that keep their meaning (C§2).
BLENDER_PASSTHROUGH = {OK, BLENDER_PYTHON_ERROR, INVALID_INPUT, QC_FAIL, TRANSIENT, CONFIG}


def map_blender_rc(rc: int, attempt: int = 1) -> int:
    """Map a Blender process return code to a stage code (C§2).

    0, 3, 65, 66, 75 and 78 pass through; a signal (negative rc) is TRANSIENT on the first attempt and
    INTERNAL after that; anything else (rc 1 included) is INTERNAL.
    """
    if rc in BLENDER_PASSTHROUGH:
        return rc
    if rc < 0:
        return TRANSIENT if attempt <= 1 else INTERNAL
    return INTERNAL
