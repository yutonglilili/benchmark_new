"""Scientific regression cases for Host deterministic comparison and isolation."""
import copy
import io
import json
import math
import unittest
from contextlib import redirect_stdout

from policies.ours.tool_pool.critic_math import compare_expected, ratio_uncertainty, chord_radius
from policies.ours.tool_pool.scripted_stage import delivery_files
from policies.ours.tool_pool.scripted_workflow import business_reference, payload_schema
from policies.ours.tool_pool.authoring import example_files
from score_ready_helpers import critic_workspace


COMPARISON = dict(default_tolerance=dict(atol=1e-6, rtol=1e-6), tolerances={}, effect_min_quality=.95)


class ExpectedCriticTests(unittest.TestCase):
    def payload(self):
        payload = business_reference('A2', 'critic')['expected_output_recipe']
        examples = example_files()
        return dict(payload, target=examples['target.json'], prepare_inputs=examples['prepare_inputs.py'])

    def test_missing_null_wrong_number_enum_bool_array_and_extra_reason(self):
        expected = dict(value=None, reason='one_sample', flag=True, array=[0., 2.], measured=0.)
        self.assertEqual(compare_expected(expected, expected, COMPARISON)['score'], 1)
        mutations = [dict(value=0), dict(reason='two_samples'), dict(flag=1),
                     dict(array=[0., 2.2]), dict(measured=None), dict(extra='unavailable')]
        for change in mutations:
            with self.subTest(change=change):
                self.assertEqual(compare_expected(dict(expected, **change), expected, COMPARISON)['score'], 0)
        missing = dict(expected); del missing['value']
        self.assertEqual(compare_expected(missing, expected, COMPARISON)['score'], 0)

    def test_tolerance_is_field_specific_and_nonfinite_is_not_zero(self):
        config = copy.deepcopy(COMPARISON)
        config['tolerances']['/a~1b/0'] = dict(atol=.1, rtol=0)
        self.assertEqual(compare_expected({'a/b':[1.05]}, {'a/b':[1.]}, config)['score'], 1)
        self.assertEqual(compare_expected({'a/b':[1.2]}, {'a/b':[1.]}, config)['score'], 0)
        self.assertEqual(compare_expected(float('nan'), 0., config)['score'], 0)
        with self.assertRaises(ValueError): compare_expected(0., float('nan'), config)
        with self.assertRaises(ValueError): compare_expected(0., 0., dict(config, effect_min_quality=0))

    def test_zero_numerator_has_finite_nonzero_propagated_uncertainty(self):
        self.assertAlmostEqual(ratio_uncertainty(0,.05,.001,.002), .02)
        self.assertAlmostEqual(ratio_uncertainty(.01,.05,.001,.002), math.hypot(.02,.008))
        for args in [(1,0,1,1), (1,1,-1,1), (float('inf'),1,1,1)]:
            with self.assertRaises(ValueError): ratio_uncertainty(*args)

    def test_chord_uncertainty_matches_numeric_derivative_including_half_angle(self):
        theta=math.pi/2;chord=math.sqrt(2);h=1e-6;angle_sigma=.01
        radius,sigma=chord_radius(chord,theta,0,angle_sigma)
        numerical=(chord/(2*math.sin((theta+h)/2))-chord/(2*math.sin((theta-h)/2)))/(2*h)
        self.assertAlmostEqual(radius,1.)
        self.assertAlmostEqual(sigma,abs(numerical)*angle_sigma,places=10)
        self.assertEqual(chord_radius(chord,-theta,0,angle_sigma),(radius,sigma))
        self.assertAlmostEqual(chord_radius(0,theta,.01,angle_sigma)[1],.01/math.sqrt(2))
        for args in [(1,0,0,0),(1,4,0,0),(1,1,-1,0)]:
            with self.assertRaises(ValueError):chord_radius(*args)

    def test_schema_accepts_both_interfaces_but_not_mixed(self):
        from jsonschema import Draft202012Validator
        validator = Draft202012Validator(payload_schema('A2'))
        recipe = business_reference('A2','critic')['expected_output_recipe']
        validator.validate(recipe)
        custom = business_reference('A2','critic')['payload']; validator.validate(custom)
        self.assertTrue(list(validator.iter_errors(dict(recipe, critic_code=custom['critic_code']))))

    def test_template_freezes_comparison_without_changing_input_payload(self):
        payload = self.payload(); original = copy.deepcopy(payload)
        files = delivery_files('A2', payload)
        self.assertEqual(json.loads(files['critic.json'])['parameters']['host_comparison'], payload['comparison'])
        self.assertEqual(payload, original)
        payload['critic']['parameters']['host_comparison'] = dict(payload['comparison'], effect_min_quality=.5)
        with self.assertRaisesRegex(ValueError, 'frozen'): delivery_files('A2', payload)
        payload = self.payload(); payload['critic']['effects'][0]['kind'] = 'execution_effect'
        payload['critic']['effects'][0]['checkpoint'] = 'consumer_completed'
        with self.assertRaisesRegex(ValueError, 'single-subject'): delivery_files('A2', payload)

    def test_generated_code_passes_real_isolated_self_test_and_missing_expectation_fails(self):
        with critic_workspace() as (root, st, sub, loaded):
            payload = self.payload()
            files = delivery_files('A2', payload)
            for name, value in files.items(): (sub/name).write_bytes(value)
            bundle_path = st.INPUTS/'prepared/p01/bundle.json'
            bundle = json.loads(bundle_path.read_text())
            bundle['target'] = dict(payload['target'], primary_Q='perception')
            bundle_path.write_text(json.dumps(bundle))
            with redirect_stdout(io.StringIO()):
                rc = st.run_critic_self_test(sub, out=root/'outputs/self_test/recipe_pass')
            report = json.loads((root/'outputs/self_test/recipe_pass/summary.json').read_text())
            self.assertEqual(rc, 0, report['failures'])
            code = (sub/'critic.py').read_text().replace("'second':case.inputs['y']", "'omitted':case.inputs['y']")
            (sub/'critic.py').write_text(code)
            with redirect_stdout(io.StringIO()):
                rc = st.run_critic_self_test(sub, out=root/'outputs/self_test/recipe_missing')
            self.assertEqual(rc, 1)


if __name__ == '__main__': unittest.main()
