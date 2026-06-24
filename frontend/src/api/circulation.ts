// Kölcsönzési műveletek + a kölcsönzések „feldúsítása" (vonalkód, olvasónév),
// mivel a /loans válasz csak azonosítókat ad vissza.

import { api } from './client'
import type { Loan, BookInstance, Reader } from './types'

export interface EnrichedLoan extends Loan {
  barcode: string | null
  readerName: string | null
}

async function enrich(loan: Loan): Promise<EnrichedLoan> {
  const [inst, reader] = await Promise.all([
    api.get<BookInstance>(`/catalog/instances/${loan.book_instance_id}`).catch(() => null),
    api.get<Reader>(`/readers/${loan.reader_id}`).catch(() => null),
  ])
  return {
    ...loan,
    barcode: inst?.barcode ?? null,
    readerName: reader?.full_name ?? null,
  }
}

export async function listActiveLoans(params: {
  reader_id?: string
  limit?: number
}): Promise<EnrichedLoan[]> {
  const qs = new URLSearchParams({
    active_only: 'true',
    limit: String(params.limit ?? 50),
  })
  if (params.reader_id) qs.set('reader_id', params.reader_id)
  const loans = await api.get<Loan[]>(`/loans?${qs.toString()}`)
  return Promise.all(loans.map(enrich))
}

export function checkOut(bookInstanceId: string, readerId: string): Promise<Loan> {
  return api.post<Loan>('/loans', {
    book_instance_id: bookInstanceId,
    reader_id: readerId,
  })
}

export function checkIn(loanId: string): Promise<Loan> {
  return api.post<Loan>(`/loans/${loanId}/return`)
}

export function renew(loanId: string): Promise<Loan> {
  return api.post<Loan>(`/loans/${loanId}/renew`)
}
