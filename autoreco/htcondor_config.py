"""Compatibility import for the repository-wide HTCondor loader.

The authoritative implementation lives in campaign.htcondor_config.
"""
from campaign.htcondor_config import (archive, credential_filename, load, submit_lines)

__all__ = ["archive", "credential_filename", "load", "submit_lines"]
