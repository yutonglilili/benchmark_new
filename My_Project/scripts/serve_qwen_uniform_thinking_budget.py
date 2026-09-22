"""Per-instance vLLM launcher: uniform native thinking budget across APIs.

vLLM 0.29 Responses does not forward thinking_token_budget. Both Chat and
Responses construct SamplingParams through from_optional, so set its default
in the API process. The engine's existing budget/transition implementation is
unchanged. No installed vLLM files or benchmark Agent algorithms are modified.
"""
import argparse
import sys


def install_budget(sampling_class, budget):
    if type(budget) is not int or budget <= 0:
        raise ValueError('Thinking budget must be a positive integer')
    original = sampling_class.from_optional

    @classmethod
    def from_optional(cls, *args, **kwargs):
        requested = kwargs.get('thinking_token_budget')
        kwargs['thinking_token_budget'] = budget if requested is None else min(requested, budget)
        return original(*args, **kwargs)

    sampling_class.from_optional = from_optional


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--thinking-budget',type=int,required=True)
    args, forwarded = parser.parse_known_args()
    if forwarded and forwarded[0] == '--':forwarded = forwarded[1:]
    from vllm.sampling_params import SamplingParams
    install_budget(SamplingParams,args.thinking_budget)
    print(f'Uniform native thinking budget: {args.thinking_budget}; Chat and Responses; thinking remains enabled',flush=True)
    sys.argv = ['vllm','serve',*forwarded]
    from vllm.entrypoints.cli.main import main as serve
    serve()


if __name__ == '__main__':main()
