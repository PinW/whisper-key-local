import logging
import sys
import tomllib
from importlib import metadata
from pathlib import Path

from .utils import is_installed_package


def project_requirements():
    if is_installed_package():
        return metadata.requires("whisper-key-local") or []
    with (Path(__file__).parents[2] / "pyproject.toml").open("rb") as project:
        return tomllib.load(project)["project"]["dependencies"]


def dependency_mismatches():
    from packaging.requirements import Requirement

    mismatches = []
    for specification in project_requirements():
        requirement = Requirement(specification)
        if requirement.marker and not requirement.marker.evaluate():
            continue
        try:
            installed = metadata.version(requirement.name)
        except metadata.PackageNotFoundError:
            installed = None
        if installed is None or (requirement.specifier and installed not in requirement.specifier):
            status = f"{installed} installed" if installed else "not installed"
            required = str(requirement.specifier).removeprefix("==")
            detail = f", {required} required" if required else ""
            mismatches.append(f"{requirement.name}    {status}{detail}")
    return mismatches


def warn_dependency_mismatches():
    logger = logging.getLogger(__name__)
    try:
        mismatches = dependency_mismatches()
    except Exception as error:
        logger.warning("Could not check dependencies: %s", error)
        return

    if mismatches:
        message = "Dependency mismatch detected:\n   " + "\n   ".join(mismatches)
        if sys.stdout is not None:
            try:
                print(f"\n ⚠︎ {message}\n", flush=True)
            except UnicodeEncodeError:
                print(f"\nWarning: {message}\n", flush=True)
        return message
