import { useEffect, useState } from "react";
import { createApiClient, type ApiClient } from "../../shared/api/client";
import type { UploadLimits } from "../../shared/api/types";
import { FilesLimits } from "./FilesLimits";

interface Props {
  api?: Pick<ApiClient, "config">;
}

/** Reads the upload limits from the server so the page never repeats numbers by hand. */
export function FilesContainer({ api }: Props) {
  const [limits, setLimits] = useState<UploadLimits | null>(null);
  useEffect(() => {
    let current = true;
    (api ?? createApiClient()).config().then(
      (config) => current && setLimits(config.upload_limits ?? null),
      // Without the server's answer the page still lists the formats, just no figures.
      () => undefined,
    );
    return () => {
      current = false;
    };
  }, [api]);
  return <FilesLimits limits={limits} />;
}
