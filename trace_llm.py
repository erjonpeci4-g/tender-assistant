"""Langfuse tracing: one trace per question, a span per step, a generation per model call.

It is off unless LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY are set (and the langfuse package is
installed), so CI and the plain CLI need neither. Self-hosted Langfuse: see compose.langfuse.yaml.

Cost: the model runs locally, so each call costs $0 in API fees. We still record tokens and time,
and an API-equivalent price per call (PRICE_PER_M_* below, USD per million tokens) so the dashboard
shows what the same traffic would cost on a paid API.
"""
import os
from contextlib import contextmanager
from pathlib import Path

ENV = Path(__file__).parent / '.env'  # local settings, not committed (see .env.example)
if ENV.exists():
    for line in ENV.read_text(encoding='utf8').splitlines():
        k, sep, v = line.partition('=')
        if sep and not k.strip().startswith('#'):
            os.environ.setdefault(k.strip(), v.strip())

PRICE_PER_M_INPUT = float(os.getenv('PRICE_PER_M_INPUT', '0.15'))   # a small hosted model, for comparison
PRICE_PER_M_OUTPUT = float(os.getenv('PRICE_PER_M_OUTPUT', '0.60'))

_client = None
if os.getenv('TRACE', '1') != '0' and os.getenv('LANGFUSE_PUBLIC_KEY') and os.getenv('LANGFUSE_SECRET_KEY'):
    try:
        from langfuse import get_client
        _client = get_client()
    except ImportError:
        pass


def enabled():
    return _client is not None


class _Obs:
    """Wraps a Langfuse span or generation; every method is a no-op when tracing is off."""

    def __init__(self, obs=None):
        self.obs = obs

    def done(self, output=None, **metadata):
        if self.obs:
            self.obs.update(output=output, metadata=metadata or None)

    def retry(self, error):
        if self.obs:
            self.obs.update(level='WARNING', status_message=f'retrying after: {error}')


class _Generation(_Obs):
    def done(self, reply):
        """reply is Ollama's /api/chat JSON: it carries token counts and timings in nanoseconds."""
        if not self.obs:
            return
        tin, tout = reply.get('prompt_eval_count', 0), reply.get('eval_count', 0)
        self.obs.update(
            output=reply.get('message', {}).get('content'),
            usage_details={'input': tin, 'output': tout},
            cost_details={'input': tin * PRICE_PER_M_INPUT / 1e6, 'output': tout * PRICE_PER_M_OUTPUT / 1e6},
            metadata={'load_s': round(reply.get('load_duration', 0) / 1e9, 2),
                      'prompt_s': round(reply.get('prompt_eval_duration', 0) / 1e9, 2),
                      'generate_s': round(reply.get('eval_duration', 0) / 1e9, 2),
                      'cost_note': 'local model: $0 actual; cost shown is the API-equivalent price'})


@contextmanager
def _observe(as_type, wrapper, **kw):
    if not _client:
        yield wrapper()
        return
    with _client.start_as_current_observation(as_type=as_type, **kw) as obs:
        w = wrapper(obs)
        try:
            yield w
        except Exception as e:
            obs.update(level='ERROR', status_message=f'{type(e).__name__}: {e}')
            raise


@contextmanager
def trace(name, question):
    """The root of one question; flushes at the end so short CLI runs are not lost."""
    with _observe('chain', _Obs, name=name, input=question) as t:
        yield t
    if _client:
        _client.flush()


def span(name, input=None, as_type='span'):
    """A step: as_type is 'retriever' for search, 'guardrail' for the checks, 'span' otherwise."""
    return _observe(as_type, _Obs, name=name, input=input)


def generation(name, body):
    return _observe('generation', _Generation, name=name, model=body.get('model'),
                    input=body.get('messages'), model_parameters=body.get('options'))


def guardrail(log):
    """Record what the guardrails did (blocked, quarantined chunks, redactions) as its own observation."""
    if _client:
        level = 'WARNING' if log.get('blocked') or log.get('quarantined') else 'DEFAULT'
        with _client.start_as_current_observation(as_type='guardrail', name='guardrails', output=log, level=level):
            pass
