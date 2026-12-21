/**
 * atlas.bin decoder (frozen layout, plan 11.6). Little endian:
 *   header (16 bytes): ASCII "FNAT", u16 version (= 1), u16 family_count, u32 count, u32 reserved
 *   then count x float16 x, count x float16 y (both 0..1), count x uint8 family, count x uint32 leaf index.
 * The sidecar atlas.json names the families and records the UMAP parameters and the embedding model digest.
 */

export const ATLAS_MAGIC = 'FNAT';
export const ATLAS_VERSION = 1;
export const ATLAS_HEADER_BYTES = 16;

export interface DecodedAtlas {
  count: number;
  familyCount: number;
  x: Float32Array;
  y: Float32Array;
  family: Uint8Array;
  leaf: Uint32Array;
}

export interface AtlasFamily {
  id: number;
  name: string;
}

/** The atlas.json sidecar. Unknown extra keys (umap params, embed model digest) are kept as they come. */
export interface AtlasMeta {
  version: number;
  count: number;
  families: AtlasFamily[];
  umap?: Record<string, unknown>;
  embed_model_digest?: string;
}

/** `empty` = nothing exported yet (zero bytes, or an HTML fallback page); `invalid` = a real file that is wrong. */
export class AtlasFormatError extends Error {
  readonly kind: 'empty' | 'invalid';
  constructor(kind: 'empty' | 'invalid', message: string) {
    super(message);
    this.name = 'AtlasFormatError';
    this.kind = kind;
  }
}

/** IEEE 754 half precision to a JS number (subnormals, infinities and NaN included). */
export function halfToFloat(h: number): number {
  const sign = h & 0x8000 ? -1 : 1;
  const exp = (h >> 10) & 0x1f;
  const frac = h & 0x3ff;
  if (exp === 0) return sign * frac * 2 ** -24;
  if (exp === 0x1f) return frac ? Number.NaN : sign * Infinity;
  return sign * (1 + frac / 1024) * 2 ** (exp - 15);
}

/** Float to the nearest half (round to nearest even). Used by tests and the dev fixture to build binaries. */
export function floatToHalf(value: number): number {
  if (Number.isNaN(value)) return 0x7e00;
  const sign = value < 0 || Object.is(value, -0) ? 0x8000 : 0;
  const a = Math.abs(value);
  if (a === Infinity || a >= 65520) return sign | 0x7c00;
  if (a < 2 ** -25) return sign;
  if (a < 2 ** -14) return sign | Math.round(a * 2 ** 24);
  const exp = Math.floor(Math.log2(a));
  let e = exp + 15;
  let frac = Math.round((a / 2 ** exp - 1) * 1024);
  if (frac === 1024) {
    frac = 0;
    e += 1;
  }
  return e >= 31 ? sign | 0x7c00 : sign | (e << 10) | frac;
}

/** Bytes a file with `count` points must have. */
export const atlasByteLength = (count: number) => ATLAS_HEADER_BYTES + count * (2 + 2 + 1 + 4);

export function decodeAtlas(buf: ArrayBuffer): DecodedAtlas {
  if (buf.byteLength === 0) throw new AtlasFormatError('empty', 'atlas.bin is empty.');
  if (buf.byteLength < ATLAS_HEADER_BYTES) throw new AtlasFormatError('invalid', 'atlas.bin is shorter than its 16-byte header.');
  const view = new DataView(buf);
  const magic = String.fromCharCode(view.getUint8(0), view.getUint8(1), view.getUint8(2), view.getUint8(3));
  if (magic !== ATLAS_MAGIC) {
    // A static host answers a missing file with its index.html: that is "not exported", not a corrupt atlas.
    if (magic.startsWith('<')) throw new AtlasFormatError('empty', 'atlas.bin is not in this snapshot.');
    throw new AtlasFormatError('invalid', 'atlas.bin does not start with FNAT.');
  }
  const version = view.getUint16(4, true);
  if (version !== ATLAS_VERSION) throw new AtlasFormatError('invalid', `atlas.bin version ${version} is not supported (expected ${ATLAS_VERSION}).`);
  const familyCount = view.getUint16(6, true);
  const count = view.getUint32(8, true);
  if (buf.byteLength !== atlasByteLength(count)) {
    throw new AtlasFormatError('invalid', `atlas.bin has ${buf.byteLength} bytes; ${count} points need ${atlasByteLength(count)}.`);
  }
  const x = new Float32Array(count);
  const y = new Float32Array(count);
  const family = new Uint8Array(count);
  const leaf = new Uint32Array(count);
  const xo = ATLAS_HEADER_BYTES;
  const yo = xo + count * 2;
  const fo = yo + count * 2;
  const lo = fo + count;
  for (let i = 0; i < count; i++) {
    x[i] = halfToFloat(view.getUint16(xo + i * 2, true));
    y[i] = halfToFloat(view.getUint16(yo + i * 2, true));
    family[i] = view.getUint8(fo + i);
    leaf[i] = view.getUint32(lo + i * 4, true);
  }
  return { count, familyCount, x, y, family, leaf };
}

/** Encode points to atlas.bin bytes (test helper and dev fixture; the real writer is `ingest/atlas.py`). */
export function encodeAtlas(points: { x: number; y: number; family: number; leaf: number }[], familyCount: number): ArrayBuffer {
  const n = points.length;
  const buf = new ArrayBuffer(atlasByteLength(n));
  const view = new DataView(buf);
  [...ATLAS_MAGIC].forEach((c, i) => view.setUint8(i, c.charCodeAt(0)));
  view.setUint16(4, ATLAS_VERSION, true);
  view.setUint16(6, familyCount, true);
  view.setUint32(8, n, true);
  points.forEach((p, i) => {
    view.setUint16(ATLAS_HEADER_BYTES + i * 2, floatToHalf(p.x), true);
    view.setUint16(ATLAS_HEADER_BYTES + n * 2 + i * 2, floatToHalf(p.y), true);
    view.setUint8(ATLAS_HEADER_BYTES + n * 4 + i, p.family);
    view.setUint32(ATLAS_HEADER_BYTES + n * 5 + i * 4, p.leaf, true);
  });
  return buf;
}

/** Validate the sidecar; returns null when it is missing or malformed (the view falls back to "Family N"). */
export function parseAtlasMeta(raw: unknown): AtlasMeta | null {
  if (!raw || typeof raw !== 'object') return null;
  const r = raw as Record<string, unknown>;
  if (typeof r.version !== 'number' || typeof r.count !== 'number' || !Array.isArray(r.families)) return null;
  const families: AtlasFamily[] = [];
  for (const f of r.families) {
    if (!f || typeof f !== 'object') return null;
    const { id, name } = f as Record<string, unknown>;
    if (typeof id !== 'number' || typeof name !== 'string') return null;
    families.push({ id, name });
  }
  const meta: AtlasMeta = { version: r.version, count: r.count, families };
  if (r.umap && typeof r.umap === 'object') meta.umap = r.umap as Record<string, unknown>;
  if (typeof r.embed_model_digest === 'string') meta.embed_model_digest = r.embed_model_digest;
  return meta;
}
