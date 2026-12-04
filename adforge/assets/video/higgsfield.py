"""Placeholder: generated video (Higgsfield) plugs in here later, behind VideoProvider.

A real implementation would generate one clip per plan shot, download it into the run folder
and return a ClipLibrary describing those clips (description = the shot description, tags =
the shot tags, usable = the whole clip). Nothing else in the pipeline needs to change.
"""

from __future__ import annotations

from adforge.models.library import ClipLibrary
from adforge.models.plan import Plan


class HiggsfieldVideoProvider:
    name = "higgsfield"

    def clips_for(self, plan: Plan) -> ClipLibrary:
        raise NotImplementedError("Higgsfield video generation is out of scope for v1")
