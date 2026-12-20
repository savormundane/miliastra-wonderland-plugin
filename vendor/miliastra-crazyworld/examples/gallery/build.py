"""Two native entrance studies. Only the position of a display panel changes."""

import argparse
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from scene_builder import P_CYL, MiliastraSceneBuilder, build_and_save


def make_scene(panel_x):
    b = MiliastraSceneBuilder("Sun court")
    limestone, ivory = (0.69, 0.59, 0.46), (0.91, 0.83, 0.67)
    teal, bronze = (0.035, 0.13, 0.14), (0.24, 0.12, 0.055)
    b.box("ground", "ground_court", -22, 22, -20, 13, -0.3, 0, limestone)
    b.box("shell", "wall_back", -10, 10, 7, 7.4, 0, 5.8, ivory)
    b.box("shell", "wall_niche", -3.3, 3.3, 6.88, 7, 0, 5.8, teal)
    for side in (-1, 1):
        x = side * 6.6
        b.box("shell", f"wall_wing_{side}", x-3.4, x+3.4, 3, 4, 0, 5.8, ivory)
        b.box("shell", f"wall_plinth_{side}", x-3.4, x+3.4, 2.9, 3, 0, 0.48, limestone)
        for i in range(9):
            u = side * (3.4 + i * 0.37)
            b.box("screen", f"fin_{side}_{i}", u-0.06, u+0.06, 2.67, 3, 0.48, 4.38, bronze)
        for i in (0, 1):
            u = side * (3.48 + i * 4.8)
            b.box("shell", f"column_{side}_{i}", u-0.11, u+0.11, 0.14, 0.45, 0, 4.38, bronze)
        b.box("shell", f"wall_return_{side}", side*9.6, side*10, 4, 7, 0, 5.8, ivory)
    b.box("shell", "roof_gallery", -10, 10, 4, 7, 5.8, 6.1, ivory)
    b.box("shell", "roof_porch", -9.5, 9.5, -0.65, 2.99, 4.38, 4.64, teal)
    b.box("shell", "beam_lip", -9.5, 9.5, -0.69, -0.65, 4.4, 4.47, (0.86, 0.46, 0.11))

    b.box("art", "plinth", -1.74, 1.74, 4.45, 5.95, 0, 0.42, ivory)
    b.box("art", "plinth_saddle", -0.48, 0.48, 4.9, 5.5, 0.42, 0.75, bronze)
    b.prefab("art", P_CYL, "sun_disc", 0, 5.2, 1.92, sx=2.5, sy=2.5, sz=0.42,
             rx=90, color=(0.97, 0.14, 0.028))

    b.box("sign", "panel_foot", panel_x-0.86, panel_x+0.86, -1.54, -0.86, 0, 0.16, bronze)
    b.box("sign", "panel_face", panel_x-0.73, panel_x+0.73, -1.32, -1.08, 0.16, 2.42, teal)
    b.box("sign", "panel_trim", panel_x-0.73, panel_x+0.73, -1.33, -1.07, 2.42, 2.48, ivory)
    b.add_vista("entry", (0, -10, 1.55), (0, 5, 1.93), lens=32)
    b.add_vista("side", (4.8, -6, 1.55), (0, 5, 1.93), lens=30)
    return b


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", choices=("blocked", "clear"), required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(sys.argv[sys.argv.index("--")+1:])
    args.out.mkdir(parents=True, exist_ok=True)
    build_and_save(make_scene(-0.42 if args.stage == "blocked" else -3.28),
                   blend_path=args.out / "court.blend", request_path=args.out / "court.request")
