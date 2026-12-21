/** MSW handlers for every API v1 route (11.5), answering PLACEHOLDER bodies marked with `X-Footnote-Placeholder: 1`. */
import { http, HttpResponse, type JsonBodyType } from 'msw';
import * as D from './data';

const API = '/api/v1';
const headers = { [D.PLACEHOLDER_HEADER]: '1', 'X-Request-Id': '0'.repeat(32) };
const ok = (body: JsonBodyType, status = 200) => HttpResponse.json(body, { status, headers });
const notFound = () => ok({ error: { code: 'not_found', message: 'The resource does not exist.', request_id: '0'.repeat(32) } }, 404);
const turns = [D.turnAnswered, D.turnRefused];

export const handlers = [
  http.get(`${API}/health`, () => ok(D.health)),
  http.get(`${API}/providers`, () => ok(D.providersBody)),
  http.post(`${API}/providers/probe`, () => ok(D.providersBody)),
  http.get(`${API}/library`, () => ok({ documents: D.library })),
  http.get(`${API}/library/atlas`, () => new HttpResponse(new ArrayBuffer(0), { headers: { ...headers, 'Content-Type': 'application/octet-stream' } })),

  http.get(`${API}/sessions`, () => ok({ sessions: [D.session] })),
  http.post(`${API}/sessions`, () => ok(D.session, 201)),
  http.get(`${API}/sessions/:sid`, ({ params }) => (params.sid === D.ids.session ? ok(D.session) : notFound())),
  http.patch(`${API}/sessions/:sid`, () => ok(D.session)),
  http.delete(`${API}/sessions/:sid`, () => new HttpResponse(null, { status: 204, headers })),

  http.get(`${API}/sessions/:sid/documents`, () => ok({ documents: D.documents })),
  http.post(`${API}/sessions/:sid/documents`, () => ok({ ...D.lease, status: 'queued', pages: null }, 202)),
  http.post(`${API}/sessions/:sid/documents/attach`, () => ok({ documents: [...D.documents, ...D.library] })),
  http.delete(`${API}/sessions/:sid/documents/:did`, () => new HttpResponse(null, { status: 204, headers })),
  http.get(`${API}/documents/:did`, ({ params }) => ok({ ...D.lease, id: String(params.did) })),
  http.get(`${API}/documents/:did/trace`, ({ params }) => ok({ ...D.trace, subject_id: String(params.did) })),
  http.get(`${API}/documents/:did/pages/:n/meta`, ({ params }) => ok({ ...D.pageMeta, document_id: String(params.did), page: Number(params.n) })),
  http.get(`${API}/documents/:did/pages/:file`, () => new HttpResponse(D.pageSvg, { headers: { ...headers, 'Content-Type': 'image/svg+xml' } })),
  http.get(`${API}/chunks/:cid`, ({ params }) => ok({ ...D.chunk, id: String(params.cid) })),

  http.post(`${API}/sessions/:sid/turns`, () => ok({ id: D.ids.turnAnswered, session_id: D.ids.session, seq: 1, status: 'running' }, 202)),
  http.get(`${API}/sessions/:sid/turns`, () => ok({ turns })),
  http.get(`${API}/turns/:tid`, ({ params }) => {
    const t = turns.find((x) => x.id === params.tid);
    return t ? ok(t) : notFound();
  }),
  http.get(`${API}/sessions/:sid/memory`, () => ok(D.memory)),
  http.post(`${API}/ask`, () => {
    const { session_id: _s, seq: _q, ...rest } = D.turnAnswered;
    return ok({ ...rest, id: null });
  }),
];
