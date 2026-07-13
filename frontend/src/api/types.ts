// A backend válaszsémáinak TypeScript-megfelelői (lásd api/routers/*).

export interface User {
  id: string
  username: string
  role: string
}

export interface BibRecord {
  id: string
  title: string
  author: string | null
  publisher: string | null
  publication_year: number | null
  isbn: string | null
  language: string | null
  description: string | null
  dublin_core: Record<string, unknown> | null
  marc_source: string | null
  created_at: string
  updated_at: string
}

export type CopyStatus = 'available' | 'on_loan' | 'reserved' | 'withdrawn' | 'lost'

export interface BookInstance {
  id: string
  bibliographic_record_id: string
  barcode: string
  branch_id: string | null
  status: CopyStatus
  condition: string | null
  acquired_at: string | null
}

export interface BibRecordDetail extends BibRecord {
  instances: BookInstance[]
}

// Teljes szöveges keresés találata (2.1): rekord + relevancia-pont.
export interface BibRecordSearchResult extends BibRecord {
  rank: number
}

// Fazettás böngészés (2.2).
export interface FacetBucket {
  value: string
  count: number
}

export interface BrowseFacets {
  author: FacetBucket[]
  publication_year: FacetBucket[]
  language: FacetBucket[]
  availability: FacetBucket[]
}

export interface BrowseResponse {
  total: number
  results: BibRecord[]
  facets: BrowseFacets
}

export type FacetField = keyof BrowseFacets

export type MembershipStatus = 'active' | 'suspended' | 'expired'

export interface Reader {
  id: string
  full_name: string
  birth_date: string | null
  email: string | null
  phone: string | null
  address: string | null
  membership_status: MembershipStatus
  guardian_id: string | null
  registered_at: string
  age: number | null
  is_minor: boolean
}

// Tartalom-alapú ajánlás (3.2): rekord + hasonlóság az olvasó ízléséhez.
export interface Recommendation extends BibRecord {
  score: number
}

// RAG-chatbot (3.5): válasz + számozott forráshivatkozások.
export interface ChatSource {
  ref: number
  source: string
  title: string | null
  chunk_index: number
  score: number
}

export interface ChatResponse {
  answer: string
  sources: ChatSource[]
  grounded: boolean
}

export interface Loan {
  id: string
  book_instance_id: string
  reader_id: string
  branch_id: string | null
  loan_date: string
  due_date: string
  return_date: string | null
  renewed_count: number
  overdue_fee: number
  fee_paid: boolean
  is_returned: boolean
}
