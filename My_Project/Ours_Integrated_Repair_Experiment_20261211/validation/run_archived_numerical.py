"""Run four unmodified archived numerical methods against current production.

Only the named class methods are loaded; obsolete A12 module imports are excluded.
No old protocol is restored and the historical test file is not modified.
"""
import ast,sys,unittest
from pathlib import Path
import numpy as np
from scipy.spatial.transform import Rotation
project=Path(__file__).resolve().parents[2];sys.path.insert(0,str(project))
source=project/'Ours_Three_Task_Experiment_20261210_Inner_Loop_Correctness/method/source/scripts/ours/tests/test_public_authoring.py'
names={'test_active_rotation_matches_independent_vectors_and_scipy','test_actual_grasp_conversion_and_nontrivial_pregrasp_axis','test_world_base_and_quaternion_orders_remain_api_specific','test_orientation_sign_and_invalid_values_raise'}
klass=next(n for n in ast.parse(source.read_text()).body if isinstance(n,ast.ClassDef) and n.name=='PublicCoordinates')
klass.body=[n for n in klass.body if isinstance(n,ast.FunctionDef) and n.name in names];assert len(klass.body)==len(names)
exec(compile(ast.Module(body=[klass],type_ignores=[]),str(source),'exec'),globals())
result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(PublicCoordinates))
sys.exit(not result.wasSuccessful())
