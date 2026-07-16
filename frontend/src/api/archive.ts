// Webarchívum-kliens (4.6): természetes nyelvű, szemantikus keresés a
// különgyűjteményben (4.5 végpontok) + archivált dokumentum lekérése.
// A szemantikus mód 503-mal jelzi, ha az embedding-modell nem elérhető.

import { api } from './client'
import type { ArchiveDocument, ArchiveSearchHit } from './types'

export type ArchiveSearchMode = 'semantic' | 'text'

export function searchArchive(
  q: string,
  mode: ArchiveSearchMode,
  limit = 50,
): Promise<ArchiveSearchHit[]> {
  const path = mode === 'semantic' ? '/archive/search/semantic' : '/archive/search'
  return api.get<ArchiveSearchHit[]>(
    `${path}?q=${encodeURIComponent(q)}&limit=${limit}`,
  )
}

export function getArchiveDocument(id: string): Promise<ArchiveDocument> {
  return api.get<ArchiveDocument>(`/archive/documents/${id}`)
}
