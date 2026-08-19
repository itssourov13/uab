from agent_runtime.isolation import IsolationMode
from agent_runtime.runners.base import PluginRunner, UnsupportedRunner
from agent_runtime.runners.in_process import InProcessRunner
from agent_runtime.runners.subprocess_runner import SubprocessRunner


def get_runner(mode: IsolationMode | str | None = None) -> PluginRunner:
    if mode is None:
        mode = IsolationMode.IN_PROCESS
    if isinstance(mode, str):
        mode = IsolationMode(mode)
    if mode == IsolationMode.IN_PROCESS:
        return InProcessRunner()
    if mode == IsolationMode.SUBPROCESS:
        return SubprocessRunner()
    if mode in (IsolationMode.CONTAINER, IsolationMode.REMOTE):
        return UnsupportedRunner(mode)
    return InProcessRunner()


__all__ = [
    "InProcessRunner",
    "PluginRunner",
    "SubprocessRunner",
    "UnsupportedRunner",
    "get_runner",
]
