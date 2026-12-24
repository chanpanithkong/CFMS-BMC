"use client";

import React, { use } from "react";
import { ModuleResourceExplorer } from "@/components/module-resource-page";

export default function DynamicModuleResourceDetailPage({
  params,
}: {
  params: Promise<{ module: string; resource: string; id: string }>;
}) {
  const { module, resource, id } = use(params);
  return <ModuleResourceExplorer moduleSlug={module} resourceSlug={resource} initialRecordId={id} />;
}
