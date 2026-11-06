"""Explicit detector selection: never infer a legacy security mode."""
import os


class DetectorConfigurationError(RuntimeError):
    pass


def configured_detector():
    detector = os.environ.get('PHI_DETECTOR')
    if detector not in ('local_llm', 'presidio'):
        # Do not echo the supplied environment value into logs or responses.
        raise DetectorConfigurationError(
            'PHI_DETECTOR must be explicitly set to local_llm or presidio'
        )
    return detector
