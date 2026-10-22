"""Physical invariants for derived targets, independent of scene task positions."""
import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from policies.ours.privileged_validation.geometry import articulation_target, derive_container, derive_grasp, surface_faces, tcp_orientation
from policies.ours.privileged_validation.verification import grasp_checks, trajectory_checks


def box(name, center, size):
    points = np.array([[-1,-1,-1],[1,-1,-1],[1,1,-1],[-1,1,-1],[-1,-1,1],[1,-1,1],[1,1,1],[-1,1,1]],float)
    points = points * np.asarray(size) / 2 + center
    quads = [(0,3,2,1),(4,5,6,7),(0,1,5,4),(3,7,6,2),(0,4,7,3),(1,2,6,5)]
    triangles = [(a,b,c) for a,b,c,d in quads] + [(a,c,d) for a,b,c,d in quads]
    return {"prim_path": name, "vertices_world": points, "triangles": np.asarray(triangles)}


def test_world_face_areas_normals_and_gripper_frame():
    mesh = box("panel", [1,2,3], [.4,.02,.5])
    centers,normals,areas = surface_faces(mesh)
    assert len(centers) == 12
    assert areas.sum() == pytest.approx(2*(.4*.02+.4*.5+.02*.5))
    assert np.allclose(np.linalg.norm(normals,axis=1),1)
    q = tcp_orientation([0,1,0],[0,0,1])
    np.testing.assert_allclose(Rotation.from_quat(q).apply([1,0,0]),[0,1,0],atol=1e-12)
    np.testing.assert_allclose(Rotation.from_quat(q).apply([0,1,0]),[0,0,1],atol=1e-12)


def test_unlabelled_handle_is_inferred_from_protrusion_and_vertical_panel():
    meshes = [box("floor",[0,0,0],[.4,.3,.012]), box("front",[0,-.15,.08],[.4,.012,.16]),
              box("part_anon",[0,-.18,.09],[.15,.02,.015])]
    grasp = derive_grasp(meshes,[0,-1,0],articulated=True)
    assert grasp.evidence["part_selection"] == "small_protruding_component"
    assert grasp.evidence["selected_parts"] == ["part_anon"]
    np.testing.assert_allclose(grasp.center,[0,-.18,.09],atol=1e-12)
    assert np.dot(grasp.outward,[0,-1,0]) > .99
    assert grasp.span_m == pytest.approx(.015)
    assert grasp_checks(grasp,grasp.center,grasp.quaternion_xyzw)["necessary_checks_passed"]
    assert not grasp_checks(grasp,grasp.center+grasp.outward*.15,grasp.quaternion_xyzw)["necessary_checks_passed"]


@pytest.mark.parametrize("yaw", [0., .7, 1.8])
def test_small_knob_keeps_vertical_jaws_and_free_object_keeps_upright_wrist(yaw):
    rotation = Rotation.from_rotvec([0, 0, yaw])
    meshes = [box("panel", [0, 0, .6], [.02, .4, .5]),
              box("handle", [.035, .14, .6], [.03, .03, .034])]
    for mesh in meshes:
        mesh["vertices_world"] = rotation.apply(mesh["vertices_world"])
    grasp = derive_grasp(meshes, rotation.apply([1, 0, 0]), articulated=True)
    np.testing.assert_allclose(Rotation.from_quat(grasp.quaternion_xyzw).apply([0, 1, 0]),
                               [0, 0, 1], atol=1e-12)
    can = box("can", [0, 0, .8], [.055, .055, .15])
    grasp = derive_grasp([can], rotation.apply([1, 0, 0]))
    np.testing.assert_allclose(Rotation.from_quat(grasp.quaternion_xyzw).apply([0, 0, 1]),
                               [0, 0, 1], atol=1e-12)


def test_joint_model_preserves_revolute_radius_and_rejects_straight_pull():
    axis={"kind":"revolute","point_world":np.array([2,-1,.5]),"direction_world":np.array([0,0,1])}
    initial=np.array([2,-.65,.5])
    curve=np.array([articulation_target(initial,np.array([0,0,0,1]),axis,0,q)[0] for q in np.linspace(0,-1.5,20)])
    assert trajectory_checks(curve,axis,initial)["rigid_model_consistent"]
    straight=initial+np.linspace(0,.3,20)[:,None]*np.array([1,0,0])
    checks = trajectory_checks(straight,axis,initial)
    assert not checks["rigid_model_consistent"]
    assert not checks["can_reject_tool_without_execution"]


def test_world_rotated_prismatic_model_and_wrong_direction():
    direction=Rotation.from_rotvec([.2,-.3,.4]).apply([0,1,0])
    axis={"kind":"prismatic","direction_world":direction}
    initial=np.array([4,2,1.2])
    curve=np.array([articulation_target(initial,np.array([0,0,0,1]),axis,0,q)[0] for q in np.linspace(0,-.18,12)])
    assert trajectory_checks(curve,axis,initial)["rigid_model_consistent"]
    wrong=curve+np.linspace(0,.05,12)[:,None]*np.cross(direction,[1,0,0])
    assert not trajectory_checks(wrong,axis,initial)["rigid_model_consistent"]


@pytest.mark.parametrize("yaw", [0., .4])
def test_container_selects_support_with_actual_vertical_clearance(yaw):
    meshes=[box("bottom",[2,3,.5],[.5,.3,.02]), box("shelf",[2,3,.61],[.5,.3,.02]),
            box("roof",[2,3,1.01],[.5,.3,.02])]
    rotation=Rotation.from_rotvec([0,0,yaw])
    for mesh in meshes:
        mesh["vertices_world"]=rotation.apply(mesh["vertices_world"])
    obj=box("object",[0,0,0],[.055,.055,.15])["vertices_world"]
    geometry=derive_container(meshes,obj,rotation.as_quat())
    assert geometry["floor_world_z"] == pytest.approx(.62)
    assert geometry["vertical_clearance_m"] > geometry["height_m"]
    assert geometry["center_world"][2] - .15/2 > .62


def test_container_rejects_an_object_that_fits_no_shelf():
    meshes=[box("bottom",[0,0,.5],[.5,.3,.02]), box("roof",[0,0,.7],[.5,.3,.02])]
    obj=box("object",[0,0,0],[.06,.06,.3])["vertices_world"]
    with pytest.raises(ValueError,match="clearance"):
        derive_container(meshes,obj,[0,0,0,1])
