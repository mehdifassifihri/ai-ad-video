"""Real overlay renderer: the Remotion project in captions_remotion/ (Node, run locally)."""

from __future__ import annotations

import shlex
import shutil
import subprocess
from pathlib import Path

from adforge.render.kinetic import OverlayProps
from adforge.render.overlay.base import OVERLAY_PIX_FMT, OverlayError
from adforge.utils.ffmpeg import append_run_log

PROJECT_DIR = Path(__file__).resolve().parents[3] / "captions_remotion"
COMPOSITION = "Captions"
STDERR_TAIL_LINES = 20


def remotion_ready(project: Path = PROJECT_DIR) -> bool:
    return shutil.which("npx") is not None and (project / "node_modules" / "remotion").is_dir()


class RemotionOverlay:
    name = "remotion"

    def __init__(self, project: Path = PROJECT_DIR) -> None:
        self.project = project

    def command(self, props_path: Path, out: Path) -> list[str]:
        npx = shutil.which("npx") or "npx"
        return [
            npx, "remotion", "render", "src/index.ts", COMPOSITION, str(out.resolve()),
            f"--props={props_path.resolve()}",
            "--codec=prores", "--prores-profile=4444", f"--pixel-format={OVERLAY_PIX_FMT}",
            "--image-format=png", "--log=error",
        ]  # fmt: skip

    def render(
        self, props: OverlayProps, props_path: Path, out: Path, log_path: Path | None = None
    ) -> Path:
        if not remotion_ready(self.project):
            raise OverlayError(
                "kinetic_stack captions need Node.js and the Remotion project: "
                f"run `cd {self.project} && npm install`"
            )
        cmd = self.command(props_path, out)
        append_run_log(log_path, f"cd {shlex.quote(str(self.project))} && {shlex.join(cmd)}")
        result = subprocess.run(cmd, cwd=self.project, capture_output=True, text=True, check=False)
        if result.returncode != 0 or not out.is_file():
            tail = "\n".join((result.stderr or result.stdout).strip().splitlines()[-20:])
            raise OverlayError(f"Remotion render failed (code {result.returncode}):\n{tail}")
        append_run_log(log_path, f"captions overlay: {len(props.phrases)} phrases → {out.name}")
        return out
