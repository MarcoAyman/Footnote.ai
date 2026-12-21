import type { ProviderStatus, Turn } from '../../api/schemas';
import { StageRow } from '../../design/primitives';
import { workspaceCopy as copy } from '../../content/workspace';
import { arr, detailOf, fmt, json, num, obj, rowStatus, specOf, stageByName, str } from './detail';

/** Request tab (Q6–Q7): the window, the exact request body (auth masked by the API), the raw reply, checks, tokens. */
export function RequestPanel({ turn, providers }: { turn: Turn | null; providers: ProviderStatus[] }) {
  const prompt = detailOf(turn, 'prompt');
  const gen = detailOf(turn, 'generate');
  const win = obj(prompt?.window);
  const est = obj(prompt?.estimate);
  const assumed = providers.find((p) => p.provider === (turn?.provider ?? str(win?.provider)))?.assumed;
  const request = turn?.request ?? obj(prompt?.request);
  const reply = turn?.reply ?? obj(gen?.reply);
  const raw = str(gen?.raw);
  const fallback = arr(gen?.fallback);
  const q6 = specOf('prompt');
  const q7 = specOf('generate');
  const prom = num(turn?.tokens?.prompt_tokens ?? gen?.prompt_tokens);
  const comp = num(turn?.tokens?.completion_tokens ?? gen?.completion_tokens);
  return (
    <div className="ws-stages">
      {!turn && <p className="ws-gb-empty">{copy.noTurn}</p>}
      <StageRow n={1} name={copy.window} code={q6.code} status={rowStatus(turn, q6)} ms={stageByName(turn, 'prompt')?.ms ?? null}>
        {turn && (
          <p>
            <b>{fmt(win?.window ?? turn.tokens?.window)}</b> tokens{assumed ? ` · ${copy.windowAssumed}` : ''} · room {fmt(win?.room)} · this request{' '}
            {fmt(est?.total)} (estimated){prompt && prompt.fits === false && <span className="ws-seal"> · did not fit</span>}
          </p>
        )}
      </StageRow>
      <StageRow n={2} name={copy.request} code={q6.code} status={rowStatus(turn, q6)}>
        {request ? <pre className="ws-pre">{json(request)}</pre> : turn && <p>{copy.dash}</p>}
      </StageRow>
      <StageRow n={3} name={copy.reply} code={q7.code} status={rowStatus(turn, q7)} ms={stageByName(turn, 'generate')?.ms ?? null}>
        {reply ? <pre className="ws-pre">{json(reply)}</pre> : raw ? <pre className="ws-pre">{raw}</pre> : turn && <p>{copy.dash}</p>}
        {fallback.length > 0 && <p className="ws-warn">fell back: {fallback.map((h) => `${str(obj(h)?.from_model)} → ${str(obj(h)?.to_model)}`).join(', ')}</p>}
      </StageRow>
      <StageRow n={4} name={copy.checks} code={q7.code} status={rowStatus(turn, q7)}>
        {gen && (
          <p>
            <span className={reply ? 'ws-ok' : 'ws-seal'}>{reply ? 'schema valid' : 'reply did not parse'}</span>
            {gen.repaired === true && <span className="ws-warn"> · repaired once</span>} · model <b>{str(gen.model) ?? turn?.model ?? copy.dash}</b>
          </p>
        )}
      </StageRow>
      <StageRow n={5} name={copy.tokens} code={q7.code} status={rowStatus(turn, q7)}>
        {turn && <p>{copy.tokensLine(fmt(prom), fmt(comp))}</p>}
      </StageRow>
    </div>
  );
}
