import { useState } from 'react';
import { isApiError } from '../../api/errors';
import type { LibraryDocument } from '../../api/schemas';
import { Button } from '../../design/primitives';
import { workspaceCopy as copy } from '../../content/workspace';

export interface AttachSamplesProps {
  disabled: boolean;
  library: LibraryDocument[];
  /** Attach library documents by id. */
  onAttach: (ids: string[]) => Promise<void>;
  /** Upload a file (the sample lease ships with the console under /samples/). */
  onUpload: (file: File) => Promise<void>;
  /** Names already in the session: those are not added twice. */
  present: string[];
}

/**
 * "Use the samples": attaches the sample documents that are in the library and uploads the synthetic sample lease
 * (served with the console) when the library does not hold it.
 */
export function AttachSamples({ disabled, library, onAttach, onUpload, present }: AttachSamplesProps) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const missing = copy.sampleFiles.filter((f) => !present.includes(f));
  const run = async () => {
    setBusy(true);
    setError(null);
    try {
      const inLibrary = library.filter((d) => missing.includes(d.file));
      if (inLibrary.length) await onAttach(inLibrary.map((d) => d.id));
      const lease = missing.find((f) => f.startsWith('Mietvertrag') && !inLibrary.some((d) => d.file === f));
      if (lease) {
        const res = await fetch(`${import.meta.env.BASE_URL}samples/${lease}`);
        if (!res.ok) throw new Error(copy.samplesMissing);
        await onUpload(new File([await res.blob()], lease, { type: 'application/pdf' }));
      }
    } catch (e) {
      setError(isApiError(e) || e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };
  if (!missing.length) return null;
  return (
    <div className="ws-samples">
      <Button variant="quiet" size="sm" disabled={disabled || busy} onClick={() => void run()} title={copy.samplesHint}>
        {copy.samples}
      </Button>
      {error && (
        <p className="ws-upload__err" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}
