"""Reusable fixed-size prefab assemblies. Coordinates are Blender XYZ in metres."""
from math import cos, radians, sin


def add_kit(builder, kit, *, origin=(0, 0, 0), yaw=0, prefix=None):
    """Append to an existing builder. Return world-space connector points and IDs."""
    angle = radians(yaw)
    c, s = cos(angle), sin(angle)
    ids = []
    label = prefix or kit

    def world(x, y, z):
        return (origin[0] + c*x + s*y, origin[1] - s*x + c*y, origin[2] + z)

    def part(name, pid, pos, scale=(1, 1, 1), turn=0):
        ids.append(builder.prefab("architecture", pid, f"{label}/{name}",
                                  *world(*pos), *scale, yaw=yaw + turn))

    if kit == "terrace":
        part("paving", 20001307, (0, 0, -0.2))
        part("table", 20001682, (0, 0, 0.0003))
        for side in (-1, 1):
            part(f"bench{side:+}", 20001510, (0, side*1.5, 0.0181))
        ports = {"west": (-2.5, 0, 0), "east": (2.5, 0, 0)}
    elif kit == "wall_corner":
        for name, x, y in [("west-post", -3, 0), ("corner-post", 0, 0), ("north-post", 0, 3)]:
            part(name, 20001317, (x, y, 0.6), (1, 1, 0.48))
        part("west-wall", 20001313, (-1.5, 0, 0.5))
        part("north-wall", 20001313, (0, 1.5, 0.5), turn=90)
        ports = {"west": (-3.25, 0, 0), "north": (0, 3.25, 0)}
    elif kit == "stair_gallery":
        part("flight", 20002151, (0, -1.2737, 0))
        part("deck", 20001307, (0, -5.15, 1.1), (0.84, 1, 1))
        for side in (-1, 1):
            for bay, y in enumerate((-3.90, -6.40)):
                part(f"rail{side:+}-{bay}", 20001313, (side*1.85, y, 1.8), turn=90)
            for end, y in enumerate((-2.90, -7.40)):
                part(f"pier{side:+}-{end}", 20001317, (side*1.85, y, 0.45), (1, 1, 0.36))
        ports = {"foot": (0, 0, 0), "landing": (0, -2.65, 1.3), "exit": (0, -7.65, 1.3)}
    else:
        raise ValueError(f"Unknown assembly: {kit!r}")
    return {"ids": ids, "ports": {name: world(*point) for name, point in ports.items()}}
