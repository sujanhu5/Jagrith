"""YAML loading that remembers line numbers. Uses the safe loader only."""
from __future__ import annotations

import yaml

from .model import ToolError


class LineDict(dict):
    line: int = 1

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.lines: dict = {}


class LineList(list):
    line: int = 1

    def __init__(self, *args):
        super().__init__(*args)
        self.lines: list[int] = []


class _Loader(yaml.SafeLoader):
    pass


def _map(loader: _Loader, node: yaml.MappingNode) -> LineDict:
    loader.flatten_mapping(node)
    out = LineDict()
    out.line = node.start_mark.line + 1
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=True)
        if not isinstance(key, (str, int, float, bool, type(None))):
            raise yaml.constructor.ConstructorError(None, None, "unsupported key", key_node.start_mark)
        out[key] = loader.construct_object(value_node, deep=True)
        out.lines[key] = key_node.start_mark.line + 1
    return out


def _seq(loader: _Loader, node: yaml.SequenceNode) -> LineList:
    out = LineList(loader.construct_object(child, deep=True) for child in node.value)
    out.line = node.start_mark.line + 1
    out.lines = [child.start_mark.line + 1 for child in node.value]
    return out


_Loader.add_constructor("tag:yaml.org,2002:map", _map)
_Loader.add_constructor("tag:yaml.org,2002:seq", _seq)


def load_all(text: str, name: str) -> list[LineDict]:
    """Every document in a file that holds several, as Kubernetes files do."""
    try:
        return [d for d in yaml.load_all(text, Loader=_Loader) if isinstance(d, LineDict)]  # noqa: S506
    except (yaml.YAMLError, RecursionError, ValueError) as error:
        mark = getattr(error, "problem_mark", None)
        raise ToolError(f"{name}{f':{mark.line + 1}' if mark else ''} is not valid YAML") from None


def load(text: str, name: str) -> LineDict:
    try:
        data = yaml.load(text, Loader=_Loader)  # noqa: S506 - subclass of SafeLoader
    except (yaml.YAMLError, RecursionError, ValueError) as error:
        mark = getattr(error, "problem_mark", None)
        where = f":{mark.line + 1}" if mark else ""
        raise ToolError(f"{name}{where} is not valid YAML") from None
    if data is None:
        return LineDict()
    if not isinstance(data, LineDict):
        raise ToolError(f"{name} must contain a YAML mapping at the top level")
    return data
