"use client";

import React, { use } from "react";
import { ModuleResourceExplorer } from "@/components/module-resource-page";

export default function DynamicModuleResourcePage({
  params,
}: {
  params: Promise<{ module: string; resource: string }>;
}) {
  const { module, resource } = use(params);
  return <ModuleResourceExplorer moduleSlug={module} resourceSlug={resource} />;
}
