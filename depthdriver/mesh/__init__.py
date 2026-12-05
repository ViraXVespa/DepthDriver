"""3D model checks that need no 3D program: read a binary glTF (.glb) and decide whether it is one solid body.

    from depthdriver.mesh import glb
    report = glb.check("body.glb")

Uses numpy only. ``dd mesh check FILE`` is the command line. A pass means the model can go on to the next step; it is
not a look approval.
"""
