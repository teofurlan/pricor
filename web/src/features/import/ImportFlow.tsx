import { useState } from "react";
import { useServerConfig } from "../../shared/api/serverConfig";
import { Button } from "../../shared/ui/atoms/Button";
import { TapeLoader } from "../../shared/ui/atoms/TapeLoader";
import { NoticeList } from "../../shared/ui/molecules/NoticeList";
import { ErrorBanner } from "../../shared/ui/organisms/ErrorBanner";
import { Stepper } from "../../shared/ui/organisms/Stepper";
import { formatDate } from "../../shared/lib/date";
import { useI18n } from "../../shared/i18n";
import { SupplierMarkupContainer } from "../export";
import { ApproveStep } from "./ApproveStep";
import { ApprovedStep } from "./ApprovedStep";
import { ColumnsStep } from "./ColumnsStep";
import { HeaderStep } from "./HeaderStep";
import { ImportProgress } from "./ImportProgress";
import { NotAPriceListNotice } from "./NotAPriceListNotice";
import { OutputPreview } from "./OutputPreview";
import { CheapestNotice } from "../comparison";
import { PreviewReport, PreviewStep } from "./PreviewStep";
import { QuestionsStep } from "./QuestionsStep";
import { UploadQueueTray } from "./UploadQueueTray";
import { UploadStep } from "./UploadStep";
import { stepAfterColumns, TITLES } from "./steps";
import type { ImportFlowSlots } from "./shellPort";
import type { ImportFlowController } from "./useImportFlow";

interface Props {
  flow: ImportFlowController;
  onHome(): void;
  slots?: ImportFlowSlots;
}

/** The rail and the stage of the import flow, driven by `useImportFlow`. */
export function ImportFlow({ flow, onHome, slots = {} }: Props) {
  const { t } = useI18n();
  const { hosted } = useServerConfig();
  const {
    api, port, session, step, busy, error, select, queue, queueDone, steps, previousStep,
    showRemito, showSigned, showDetail, showPreviewReport, preview, starting, importStage, slowStart, handoffReading,
  } = flow;
  const { apis, exportNudge, format, drawers, memories } = port;
  const [markupEditing, setMarkupEditing] = useState(false);
  const [columnsEditing, setColumnsEditing] = useState(false);
  // The file preview shows prices with this supplier's markup, so saving one reads the file again.
  const [markupRevision, setMarkupRevision] = useState(0);
  const workingText = t(slowStart ? "common.working.slowStart" : hosted ? "common.working.hosted" : "common.working");
  const loadingPreview = <div className="stack"><TapeLoader text={t("common.loading")} /><div className="loading-rules" aria-hidden="true"><span /><span /><span /></div></div>;

  return (
    <>
      <div className="rail">
        {queue && <UploadQueueTray items={queue} busy={busy} {...(queueDone && { onContinueAnyway: flow.continueQueueFileAnyway })} />}
        <Stepper steps={steps} onSelect={select} />
        {session && (
          <dl className="rail__session">
            <dt>{t("session.supplier")}</dt>
            <dd>{session.supplier_name}</dd>
            <dt>{t("session.file")}</dt>
            <dd>{session.file_name}</dd>
          </dl>
        )}
      </div>
      <main className="stage">
        <h1 ref={flow.stageTitleRef} tabIndex={-1} className="stage__title">{queueDone ? t("queue.title.done") : showRemito ? t("remito.title") : showSigned ? t("remito.signed") : t(TITLES[step].title)}</h1>
        <p className="stage__lede">{queueDone ? t("queue.lede.done") : session && (showRemito || showSigned) ? t("remito.lede", { supplier: session.supplier_name, file: session.file_name }) : t(step === "upload" && hosted ? "lede.upload.hosted" : TITLES[step].lede)}</p>
        {flow.resetPrompt && (
          <div
            ref={flow.resetDialogRef}
            tabIndex={-1}
            className="workspace-switch reset-confirm"
            role="alertdialog"
            aria-labelledby="reset-confirm-body"
            onKeyDown={(event) => { if (event.key === "Escape") flow.setResetPrompt(false); }}
          >
            <p id="reset-confirm-body">{t("reset.confirm.body")}</p>
            <div className="workspace-switch__actions">
              <Button className="button--danger" onClick={flow.performResetToUpload}>{t("reset.confirm.yes")}</Button>
              <Button variant="quiet" onClick={() => flow.setResetPrompt(false)}>{t("reset.confirm.cancel")}</Button>
            </div>
          </div>
        )}
        {session && <NoticeList notices={session.notices} compact={step !== "columns"} />}
        {error?.code === "not_a_price_list" && flow.lastInputRef.current ? (
          <NotAPriceListNotice
            error={error}
            fileName={flow.lastInputRef.current.file.name}
            busy={busy}
            onContinueAnyway={() => void flow.upload({ ...flow.lastInputRef.current!, continueAnyway: true })}
          />
        ) : (
          <ErrorBanner error={error ?? preview.error} />
        )}
        {flow.failedHandoff && step === "upload" && !handoffReading && (
          <div className="actions">
            <Button
              variant="primary"
              disabled={busy}
              onClick={() => void flow.startHandoffRef.current(flow.failedHandoff!)}
            >
              {t("upload.handoffRetry")}
            </Button>
          </div>
        )}
        {slots.afterErrors}
        {queue && !queueDone && session && !session.approved && (
          <div className="actions"><Button variant="quiet" disabled={busy} onClick={flow.skipCurrent}>{t("queue.skip")}</Button></div>
        )}
        {busy && !handoffReading && (
          starting ? (
            <ImportProgress
              stage={importStage}
              fallbackText={workingText}
              slowStart={slowStart}
              showLoader={step !== "upload"}
            />
          ) : (
            <div className="working" role="status">
              <TapeLoader size="small" text={workingText} />
            </div>
          )
        )}

        {slots.beforeUpload}
        {(step === "upload" || queueDone) && (
          <UploadStep
            active={step === "upload"}
            busy={busy}
            queue={queue}
            queueDone={queueDone}
            showSignInNudge={exportNudge.showSignIn}
            onDismissSignInNudge={exportNudge.dismiss}
            onDownloadCombined={flow.combinedApi ? flow.downloadCombined : undefined}
            onRestart={() => select("upload")}
            handoffReading={handoffReading}
            readingWait={workingText}
            savedSuppliers={flow.savedSuppliers}
            sampleApi={apis.sample}
            onSubmit={flow.upload}
            onSubmitMany={flow.combinedApi ? flow.startQueue : undefined}
            onInspectSheets={flow.inspectSheets}
          />
        )}
        {session?.mode === "reuse" && (step === "header" || step === "columns" || step === "questions") && (
          <p className="recognized">
            <span className="recognized__tick" aria-hidden="true">✓</span>
            <span>
              {session.based_on_approved_at
                ? t("flow.recognizedOn", { date: formatDate(session.based_on_approved_at) })
                : t("flow.recognized")}
            </span>
          </p>
        )}
        {step === "header" && session && (
          <HeaderStep session={session} busy={busy} onChoose={flow.chooseHeader} />
        )}
        {step === "columns" && session && (
          <ColumnsStep
            session={session}
            headerNeeded={flow.headerNeeded}
            busy={busy}
            sample={flow.sample}
            onChangeHeader={() => flow.setStep("header")}
            onConfirm={flow.confirmColumns}
          />
        )}
        {step === "questions" && session && (
          <QuestionsStep
            session={session}
            questions={flow.visibleQuestions}
            answers={flow.effectiveAnswers}
            busy={busy}
            answering={flow.answeringCount > 0}
            saved={flow.answerSaved && flow.answeringCount === 0}
            memories={memories}
            sample={flow.sample}
            finalCosts={flow.finalCosts}
            reopenId={flow.reopenId}
            assistantOpen={drawers.assistantOpen}
            onOpenGeneralAssistant={drawers.openGeneralAssistant}
            onAssistantOpenChange={drawers.onAssistantOpenChange}
            onAnswer={flow.answer}
            onContinue={async () => {
              await flow.answerQueueRef.current;
              // The last answer may have reopened something; go where the server says.
              const latest = flow.sessionRef.current;
              if (latest) flow.setStep(stepAfterColumns(latest));
            }}
            onRemember={apis.memory ? flow.rememberSuggestion : undefined}
            onAsk={(questionId, message, history) => flow.askQuestion(session.id, questionId, message, history)}
            onManualRate={flow.setManualRate}
            onRefreshRate={flow.refreshRate}
            onShowDetail={() => flow.setStep("columns")}
          />
        )}
        {showRemito && session && (
          <ApproveStep
            page={preview.page}
            loading={loadingPreview}
            supplier={session.supplier_name}
            comparison={flow.comparison}
            cheapest={<CheapestNotice api={api} sessionId={session.id} revision={flow.planRevision} />}
            assumptions={flow.assumptions}
            busy={busy}
            filePreview={api.outputPreview && (
              <OutputPreview
                load={api.outputPreview}
                sessionId={session.id}
                revision={`${flow.planRevision}|${format.summary}|${markupRevision}`}
                columnsApi={apis.standardColumns}
                onEditing={setColumnsEditing}
              />
            )}
            formatSummary={format.summary}
            onOpenFormat={format.open}
            markup={apis.supplierMarkup && format.pricedMarkup !== null && (
              <SupplierMarkupContainer
                key={session.supplier_name}
                api={apis.supplierMarkup}
                supplier={session.supplier_name}
                storeMarkup={format.pricedMarkup}
                onEditing={setMarkupEditing}
                onSaved={() => setMarkupRevision((value) => value + 1)}
              />
            )}
            signBlocked={markupEditing || columnsEditing}
            onChange={flow.changeAssumption}
            onRows={flow.openRows}
            onBack={previousStep ? () => select(previousStep.id) : undefined}
            onSign={flow.approve}
          />
        )}
        {showDetail && session && (
          <PreviewStep
            api={api}
            session={session}
            preview={preview}
            loading={loadingPreview}
            busy={busy}
            restoringIgnored={flow.restoringIgnored}
            rateChanged={flow.rateChanged}
            resolutionNotice={flow.resolutionNotice}
            planRevision={flow.planRevision}
            focusTarget={flow.focusPreviewTarget}
            onFocusRowConsumed={() => flow.setFocusPreviewTarget(null)}
            onManualRate={flow.setManualRate}
            onRefreshRate={flow.refreshRate}
            onRestoreIgnored={() => void flow.handleRestoreIgnored()}
            onLoadRowContext={flow.loadRowContext}
            onResolveRows={flow.handleResolveRows}
            onBack={() => (session.approved ? flow.setStep("approve") : flow.setRowsOpen(false))}
          />
        )}
        {showPreviewReport && session && (
          <PreviewReport api={api} session={session} onBack={() => flow.setReportOpen(false)} />
        )}
        {showSigned && session && (
          <ApprovedStep
            api={api}
            session={session}
            page={preview.page}
            loading={loadingPreview}
            busy={busy}
            links={flow.links(session.id)}
            onSaveNote={apis.memory ? flow.saveNote : undefined}
            showSignInNudge={exportNudge.showSignIn}
            onDismissSignInNudge={exportNudge.dismiss}
            queue={queue}
            queueIndex={flow.queueIndex}
            onImportFrom={flow.importFrom}
            onHome={onHome}
            comparison={flow.comparison}
            assumptions={flow.assumptions}
            tab={flow.approveTab}
            onTabChange={flow.setApproveTab}
            storeApi={apis.storeUpdate}
            markupApi={apis.supplierMarkup}
            storeFile={flow.storeFile?.sessionId === session.id ? flow.storeFile.file : null}
            onStoreFile={(file) => flow.setStoreFile({ sessionId: session.id, file })}
            onOpenFormat={port.format.open}
            sheets={flow.sheets}
          />
        )}
        {previousStep && !showRemito && (
          <div className="step-nav">
            <Button variant="quiet" disabled={busy} onClick={() => select(previousStep.id)}>
              {t("step.back")}
            </Button>
          </div>
        )}
      </main>
    </>
  );
}
