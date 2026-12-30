"""One plain sentence for each problem an engineer can run into (review I8), shared by the CLI and the viewer."""

from __future__ import annotations


def plain_message(e: Exception) -> str:
    from lxml.etree import XMLSyntaxError

    from .change.ops import ChangeRefused
    from .model.changeset import ChangeRejected
    from .model.lock import PlantBusy
    from .model.plant import AmbiguousRef, UnknownRef
    from .model.repo import NewErrors
    from .model.sources import SourceModified
    from .strings import say

    if isinstance(e, UnknownRef):
        return say("no_item", ref=e.ref)
    if isinstance(e, AmbiguousRef):
        return say(
            "ambiguous",
            ref=e.ref,
            drawings=", ".join(e.drawings) or "this drawing",
            example=f"{(e.drawings or ['<drawing>'])[0]}:{e.ref}",
        )
    if isinstance(e, NewErrors):
        return say("new_errors", n=len(e.errors), errors="error" if len(e.errors) == 1 else "errors")
    if isinstance(e, PlantBusy):
        return say("busy")
    if isinstance(e, SourceModified):
        return say("source_modified", path=getattr(e, "path", str(e)))
    if isinstance(e, ChangeRejected):
        return say("change_rejected", reason=str(e))
    if isinstance(e, ChangeRefused):
        return say("change_refused", reason=str(e))
    if isinstance(e, XMLSyntaxError):
        return say("not_dexpi")
    if isinstance(e, (FileNotFoundError, IsADirectoryError)):
        return say("no_file", file=getattr(e, "filename", "") or str(e))
    return say("unexpected")
