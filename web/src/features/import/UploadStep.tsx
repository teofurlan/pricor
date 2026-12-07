import type { ComponentProps } from "react";
import type { SampleApiClient } from "../../shared/api/client";
import { SignInNudge } from "../../components/molecules/SignInNudge";
import { UploadForm } from "./UploadForm";
import { QueueSummary, type QueueItem } from "./UploadQueueTray";

type FormProps = ComponentProps<typeof UploadForm>;

interface Props {
  /** The upload step is the current one; the queue summary can show on top of any step. */
  active: boolean;
  busy: boolean;
  queue: QueueItem[] | null;
  queueDone: boolean;
  showSignInNudge: boolean;
  onDismissSignInNudge: () => void;
  onDownloadCombined?: ComponentProps<typeof QueueSummary>["onDownload"];
  onRestart: () => void;
  handoffReading: { fileName: string; supplierName: string } | null;
  /** The "working" line shown on the dropzone while a hand-off is read. */
  readingWait: string;
  savedSuppliers: string[];
  sampleApi: SampleApiClient | null;
  onSubmit: FormProps["onSubmit"];
  onSubmitMany?: FormProps["onSubmitMany"];
  onInspectSheets: NonNullable<FormProps["onInspectSheets"]>;
}

/** The upload step: the file form, or the queue summary once every file of a queue is done. */
export function UploadStep({
  active,
  busy,
  queue,
  queueDone,
  showSignInNudge,
  onDismissSignInNudge,
  onDownloadCombined,
  onRestart,
  handoffReading,
  readingWait,
  savedSuppliers,
  sampleApi,
  onSubmit,
  onSubmitMany,
  onInspectSheets,
}: Props) {
  return (
    <>
      {queueDone && queue && (
        <>
          <QueueSummary items={queue} busy={busy} onDownload={onDownloadCombined} onRestart={onRestart} />
          {showSignInNudge && <SignInNudge onDismiss={onDismissSignInNudge} />}
        </>
      )}
      {active && !queueDone && (
        <div className="upload-step">
          <UploadForm
            busy={busy}
            {...(handoffReading && { reading: { ...handoffReading, wait: readingWait } })}
            onSubmit={onSubmit}
            {...(onSubmitMany && { onSubmitMany })}
            onInspectSheets={onInspectSheets}
            savedSuppliers={savedSuppliers}
            {...(sampleApi && {
              onListSamples: () => sampleApi.listSamples(),
              onLoadSample: (sample) => sampleApi.downloadSample(sample),
            })}
          />
        </div>
      )}
    </>
  );
}
