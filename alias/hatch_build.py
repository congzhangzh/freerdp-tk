"""freerdp-tk depends on rdp-kit-client of exactly its own version (both come from
the same tag), so the alias never runs with a different release."""

from hatchling.metadata.plugin.interface import MetadataHookInterface


class AliasHook(MetadataHookInterface):
    def update(self, metadata):
        metadata["dependencies"] = [f"rdp-kit-client=={metadata['version']}"]
