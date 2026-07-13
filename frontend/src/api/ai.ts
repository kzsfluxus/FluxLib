// AI-szolgáltatások kliense (3.6): tartalom-alapú ajánlások (3.2) és
// RAG-chatbot (3.5). Az ajánló pgvector-alapú (LLM nélkül is él); a chat
// 503/504-gyel jelzi, ha az Ollama vagy az embedding-modell nem elérhető.

import { api } from './client'
import type { ChatResponse, Recommendation } from './types'

export function getRecommendations(
  readerId: string,
  limit = 5,
): Promise<Recommendation[]> {
  return api.get<Recommendation[]>(
    `/readers/${readerId}/recommendations?limit=${limit}`,
  )
}

export function askChat(question: string): Promise<ChatResponse> {
  return api.post<ChatResponse>('/ai/chat', { question })
}
