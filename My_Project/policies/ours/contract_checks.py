"""Deterministic structural checks; these are not task-success predicates."""
from .preparation_check import validate_schema


def check(value, schema):
    import numpy as np
    errors = []
    if not schema:
        return errors
    if value is None and schema.get('nullable') is True:
        return errors
    kind = schema.get('type')
    types = {'dict': dict, 'list': list, 'tuple': tuple, 'array': np.ndarray,
             'number': (float, int, np.number), 'string': str, 'bool': bool}
    if kind in types and not isinstance(value, types[kind]):
        return ['output type violates declared contract']
    if kind == 'number' and isinstance(value, (bool, np.bool_)):
        return ['boolean is not a declared number']
    if isinstance(value, dict):
        for name in schema.get('required', []):
            if name not in value:
                errors.append('missing key ' + name)
        for name, child in schema.get('properties', {}).items():
            if name in value:
                errors.extend(name + ': ' + e for e in check(value[name], child))
    if 'items' in schema:
        if not isinstance(value, (list, tuple, np.ndarray)) or (isinstance(value, np.ndarray) and value.ndim == 0):
            errors.append('items require a sequence')
        elif isinstance(schema['items'], list):
            if len(value) != len(schema['items']):
                errors.append('positional items length mismatch')
            for index, (element, child) in enumerate(zip(value, schema['items'])):
                errors.extend(f'[{index}]: ' + e for e in check(element, child))
        else:
            for index, element in enumerate(value):
                errors.extend(f'[{index}]: ' + e for e in check(element, schema['items']))
    if isinstance(value, (list, tuple, np.ndarray, int, float, np.number)) and any(
            key in schema for key in ('shape', 'finite', 'minimum', 'maximum')):
        try:
            array = np.asarray(value)
            if 'shape' in schema and (array.ndim != len(schema['shape']) or any(
                    d is not None and d != actual for d, actual in zip(schema['shape'], array.shape))):
                errors.append('shape mismatch')
            if schema.get('finite') and not np.isfinite(array).all():
                errors.append('nonfinite value')
            if 'minimum' in schema and np.any(array < schema['minimum']):
                errors.append('below minimum')
            if 'maximum' in schema and np.any(array > schema['maximum']):
                errors.append('above maximum')
        except (TypeError, ValueError):
            errors.append('numeric constraint unsupported for value')
    return errors

