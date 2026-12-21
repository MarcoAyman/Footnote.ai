import { describe, expect, it } from 'vitest';
import { type AtlasFormatError, atlasByteLength, decodeAtlas, encodeAtlas, floatToHalf, halfToFloat, parseAtlasMeta } from './atlas-decode';

/** A hand-built file: 3 points, 2 families. Halves: 0x3800 = 0.5, 0x3400 = 0.25, 0x3A00 = 0.75, 0x0000 = 0, 0x3C00 = 1. */
function handBuilt(): ArrayBuffer {
  const bytes = [
    0x46, 0x4e, 0x41, 0x54, // FNAT
    0x01, 0x00, // version 1
    0x02, 0x00, // 2 families
    0x03, 0x00, 0x00, 0x00, // 3 points
    0x00, 0x00, 0x00, 0x00, // reserved
    0x00, 0x38, 0x00, 0x34, 0x00, 0x3c, // x = 0.5, 0.25, 1
    0x00, 0x3a, 0x00, 0x00, 0x00, 0x38, // y = 0.75, 0, 0.5
    0x00, 0x01, 0x01, // families 0, 1, 1
    0x07, 0x00, 0x00, 0x00, 0x00, 0x01, 0x00, 0x00, 0xff, 0xff, 0x00, 0x00, // leaves 7, 256, 65535
  ];
  return new Uint8Array(bytes).buffer;
}

describe('atlas.bin decoder', () => {
  it('decodes a hand-built little-endian fixture', () => {
    const a = decodeAtlas(handBuilt());
    expect(a.count).toBe(3);
    expect(a.familyCount).toBe(2);
    expect(Array.from(a.x)).toEqual([0.5, 0.25, 1]);
    expect(Array.from(a.y)).toEqual([0.75, 0, 0.5]);
    expect(Array.from(a.family)).toEqual([0, 1, 1]);
    expect(Array.from(a.leaf)).toEqual([7, 256, 65535]);
  });

  it('round-trips through the encoder within half precision', () => {
    const pts = Array.from({ length: 500 }, (_, i) => ({ x: (i * 37 % 1000) / 1000, y: (i * 91 % 1000) / 1000, family: i % 9, leaf: i * 3 }));
    const a = decodeAtlas(encodeAtlas(pts, 9));
    expect(a.count).toBe(500);
    pts.forEach((p, i) => {
      expect(Math.abs(a.x[i]! - p.x)).toBeLessThan(0.001);
      expect(Math.abs(a.y[i]! - p.y)).toBeLessThan(0.001);
      expect(a.family[i]).toBe(p.family);
      expect(a.leaf[i]).toBe(p.leaf);
    });
  });

  it('has the documented size', () => {
    expect(handBuilt().byteLength).toBe(atlasByteLength(3));
    expect(atlasByteLength(0)).toBe(16);
  });

  it('decodes an empty point set', () => {
    expect(decodeAtlas(encodeAtlas([], 0)).count).toBe(0);
  });

  it('treats zero bytes and an HTML fallback as "not exported", other damage as invalid', () => {
    const kind = (b: ArrayBuffer) => {
      try {
        decodeAtlas(b);
      } catch (e) {
        return (e as AtlasFormatError).kind;
      }
      return 'ok';
    };
    expect(kind(new ArrayBuffer(0))).toBe('empty');
    expect(kind(new TextEncoder().encode('<!doctype html><html></html>').buffer as ArrayBuffer)).toBe('empty');
    expect(kind(new ArrayBuffer(8))).toBe('invalid');
    const bad = new Uint8Array(handBuilt());
    bad[0] = 0x58;
    expect(kind(bad.buffer)).toBe('invalid');
    const ver = new Uint8Array(handBuilt());
    ver[4] = 2;
    expect(kind(ver.buffer)).toBe('invalid');
    expect(kind(handBuilt().slice(0, 30))).toBe('invalid');
  });

  it('converts halves like IEEE 754', () => {
    expect(halfToFloat(0x3c00)).toBe(1);
    expect(halfToFloat(0xc000)).toBe(-2);
    expect(halfToFloat(0x0001)).toBe(2 ** -24);
    expect(halfToFloat(0x7c00)).toBe(Infinity);
    expect(Number.isNaN(halfToFloat(0x7e00))).toBe(true);
    for (const v of [0, 0.5, 0.333, 1, 0.0001, 0.999]) expect(Math.abs(halfToFloat(floatToHalf(v)) - v)).toBeLessThan(Math.max(v / 1000, 1e-7));
  });

  it('validates the sidecar', () => {
    const ok = parseAtlasMeta({ version: 1, count: 3, families: [{ id: 0, name: 'Statutes' }], umap: { n_neighbors: 15 }, embed_model_digest: 'sha256:ab' });
    expect(ok?.families[0]?.name).toBe('Statutes');
    expect(ok?.embed_model_digest).toBe('sha256:ab');
    expect(parseAtlasMeta(null)).toBeNull();
    expect(parseAtlasMeta({ version: 1, count: 3, families: [{ id: 'x' }] })).toBeNull();
  });
});
