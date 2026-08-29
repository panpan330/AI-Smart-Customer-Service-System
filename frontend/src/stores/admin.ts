import { ref } from 'vue'

import {
  ApiError,
  createKnowledgeBase as apiCreateKnowledgeBase,
  deleteDocument as apiDeleteDocument,
  getKnowledgeBase,
  listDocuments,
  listKnowledgeBases,
  retryDocument,
  updateKnowledgeBase as apiUpdateKnowledgeBase,
  uploadDocument as apiUploadDocument,
} from '../api/client'
import type {
  DeleteDocumentResponse,
  DocumentListItem,
  KnowledgeBase,
  KnowledgeBasePayload,
  PaginationMeta,
  UploadResponse,
} from '../types'
import { useAuth } from './auth'

const knowledgeBases = ref<KnowledgeBase[]>([])
const kbMeta = ref<PaginationMeta | null>(null)
const kbLoading = ref(false)
const kbError = ref<string | null>(null)
const kbPage = ref(1)
const creatingKb = ref(false)
const createKbError = ref<string | null>(null)

const activeKnowledgeBase = ref<KnowledgeBase | null>(null)
const documents = ref<DocumentListItem[]>([])
const docMeta = ref<PaginationMeta | null>(null)
const docLoading = ref(false)
const docError = ref<string | null>(null)
const docPage = ref(1)
const docStatusFilter = ref<string | undefined>(undefined)

const uploading = ref(false)
const uploadError = ref<string | null>(null)
const deletingIds = ref<Set<string>>(new Set())
const retryingIds = ref<Set<string>>(new Set())
const savingKb = ref(false)
const saveKbError = ref<string | null>(null)

// ---- 陈旧响应防护（REASONIX_v0.4.0 第 12 节第 11 项）----
// 每类请求持有独立 AbortController：同类新请求开始时取消旧请求；
// clear/退出/卸载时 cancelRequests() 取消全部进行中请求。
// 每个请求附带 generation：响应返回时若代际已变（被新请求/clear 取代），
// 直接丢弃，即使 abort 与响应完成发生竞争也不会覆盖当前状态。
let kbListCtrl: AbortController | null = null
let kbDetailCtrl: AbortController | null = null
let docListCtrl: AbortController | null = null
let writeCtrl: AbortController | null = null
let kbListGen = 0
let kbDetailGen = 0
let docListGen = 0
let writeGen = 0

function isAbortError(err: unknown): boolean {
  return err instanceof DOMException && err.name === 'AbortError'
}

/** 取消所有进行中的管理员请求并使进行中响应全部失效（不清理已展示数据）。 */
function cancelRequests(): void {
  kbListCtrl?.abort()
  kbListCtrl = null
  kbDetailCtrl?.abort()
  kbDetailCtrl = null
  docListCtrl?.abort()
  docListCtrl = null
  writeCtrl?.abort()
  writeCtrl = null
  kbListGen += 1
  kbDetailGen += 1
  docListGen += 1
  writeGen += 1
}

export function useAdminStore() {
  const auth = useAuth()

  async function loadKnowledgeBases(page = 1): Promise<void> {
    kbListCtrl?.abort()
    const ctrl = new AbortController()
    kbListCtrl = ctrl
    const gen = ++kbListGen
    kbLoading.value = true
    kbError.value = null
    try {
      const envelope = await listKnowledgeBases(
        { page, page_size: 20 },
        auth.token.value,
        ctrl.signal,
      )
      if (gen !== kbListGen) return
      knowledgeBases.value = envelope.data.items
      kbMeta.value = envelope.meta
      kbPage.value = page
    } catch (err) {
      if (isAbortError(err)) return
      if (gen !== kbListGen) return
      kbError.value = err instanceof ApiError ? err.message : '加载知识库失败'
    } finally {
      if (gen === kbListGen) kbLoading.value = false
    }
  }

  async function createKnowledgeBase(payload: {
    name: string
    description: string
    routing_keywords?: string[]
  }): Promise<KnowledgeBase> {
    writeCtrl?.abort()
    const ctrl = new AbortController()
    writeCtrl = ctrl
    const gen = ++writeGen
    creatingKb.value = true
    createKbError.value = null
    try {
      const kb = await apiCreateKnowledgeBase(payload, auth.token.value, ctrl.signal)
      if (gen !== writeGen) throw new DOMException('Aborted', 'AbortError')
      await loadKnowledgeBases(1)
      return kb
    } catch (err) {
      if (isAbortError(err) || gen !== writeGen) {
        // 被取消/被新操作取代：不写回错误状态，交由调用方决定
        throw err
      }
      createKbError.value =
        err instanceof ApiError ? err.message : '创建知识库失败'
      throw err
    } finally {
      if (gen === writeGen) creatingKb.value = false
    }
  }

  async function loadKnowledgeBase(id: string): Promise<KnowledgeBase | null> {
    kbDetailCtrl?.abort()
    const ctrl = new AbortController()
    kbDetailCtrl = ctrl
    const gen = ++kbDetailGen
    try {
      const kb = await getKnowledgeBase(id, auth.token.value, ctrl.signal)
      if (gen !== kbDetailGen) return null
      activeKnowledgeBase.value = kb
      return kb
    } catch (err) {
      if (isAbortError(err) || gen !== kbDetailGen) return null
      if (err instanceof ApiError && err.status === 404) {
        activeKnowledgeBase.value = null
        return null
      }
      throw err
    }
  }

  async function saveKnowledgeBase(
    id: string,
    payload: KnowledgeBasePayload,
  ): Promise<void> {
    writeCtrl?.abort()
    const ctrl = new AbortController()
    writeCtrl = ctrl
    const gen = ++writeGen
    savingKb.value = true
    saveKbError.value = null
    try {
      const updated = await apiUpdateKnowledgeBase(
        id,
        payload,
        auth.token.value,
        ctrl.signal,
      )
      if (gen !== writeGen) throw new DOMException('Aborted', 'AbortError')
      activeKnowledgeBase.value = updated
    } catch (err) {
      if (isAbortError(err) || gen !== writeGen) {
        throw err
      }
      saveKbError.value =
        err instanceof ApiError ? err.message : '保存失败'
      throw err
    } finally {
      if (gen === writeGen) savingKb.value = false
    }
  }

  async function loadDocuments(
    knowledgeBaseId: string,
    page = 1,
    status?: string,
  ): Promise<void> {
    docListCtrl?.abort()
    const ctrl = new AbortController()
    docListCtrl = ctrl
    const gen = ++docListGen
    docLoading.value = true
    docError.value = null
    try {
      const envelope = await listDocuments(
        knowledgeBaseId,
        { page, page_size: 20, status },
        auth.token.value,
        ctrl.signal,
      )
      if (gen !== docListGen) return
      documents.value = envelope.data.items
      docMeta.value = envelope.meta
      docPage.value = page
      docStatusFilter.value = status
    } catch (err) {
      if (isAbortError(err)) return
      if (gen !== docListGen) return
      docError.value = err instanceof ApiError ? err.message : '加载文档失败'
    } finally {
      if (gen === docListGen) docLoading.value = false
    }
  }

  async function uploadDocumentToKb(
    knowledgeBaseId: string,
    file: File,
  ): Promise<UploadResponse> {
    writeCtrl?.abort()
    const ctrl = new AbortController()
    writeCtrl = ctrl
    const gen = ++writeGen
    uploading.value = true
    uploadError.value = null
    try {
      const response = await apiUploadDocument(
        knowledgeBaseId,
        file,
        auth.token.value,
        ctrl.signal,
      )
      if (gen !== writeGen) throw new DOMException('Aborted', 'AbortError')
      await loadDocuments(knowledgeBaseId, docPage.value, docStatusFilter.value)
      return response
    } catch (err) {
      if (isAbortError(err) || gen !== writeGen) {
        throw err
      }
      uploadError.value =
        err instanceof ApiError ? err.message : '上传失败'
      throw err
    } finally {
      if (gen === writeGen) uploading.value = false
    }
  }

  async function deleteDoc(
    knowledgeBaseId: string,
    documentId: string,
  ): Promise<void> {
    if (deletingIds.value.has(documentId)) return
    writeCtrl?.abort()
    const ctrl = new AbortController()
    writeCtrl = ctrl
    const gen = ++writeGen
    deletingIds.value.add(documentId)
    try {
      const result: DeleteDocumentResponse | null = await apiDeleteDocument(
        documentId,
        auth.token.value,
        ctrl.signal,
      )
      if (gen !== writeGen) throw new DOMException('Aborted', 'AbortError')
      if (result === null) {
        // 204：已删除，从列表移除
        documents.value = documents.value.filter((d) => d.id !== documentId)
      } else {
        await loadDocuments(knowledgeBaseId, docPage.value, docStatusFilter.value)
      }
    } catch (err) {
      if (isAbortError(err) || gen !== writeGen) throw err
      // 其他错误冒泡给调用方
      throw err
    } finally {
      deletingIds.value.delete(documentId)
    }
  }

  async function retryDoc(
    knowledgeBaseId: string,
    documentId: string,
  ): Promise<void> {
    if (retryingIds.value.has(documentId)) return
    writeCtrl?.abort()
    const ctrl = new AbortController()
    writeCtrl = ctrl
    const gen = ++writeGen
    retryingIds.value.add(documentId)
    try {
      await retryDocument(documentId, auth.token.value, ctrl.signal)
      if (gen !== writeGen) throw new DOMException('Aborted', 'AbortError')
      await loadDocuments(knowledgeBaseId, docPage.value, docStatusFilter.value)
    } catch (err) {
      if (isAbortError(err) || gen !== writeGen) throw err
      throw err
    } finally {
      retryingIds.value.delete(documentId)
    }
  }

  function clear(): void {
    cancelRequests()
    knowledgeBases.value = []
    kbMeta.value = null
    kbLoading.value = false
    kbError.value = null
    kbPage.value = 1
    creatingKb.value = false
    createKbError.value = null
    activeKnowledgeBase.value = null
    documents.value = []
    docMeta.value = null
    docLoading.value = false
    docError.value = null
    docPage.value = 1
    docStatusFilter.value = undefined
    uploading.value = false
    uploadError.value = null
    deletingIds.value = new Set()
    retryingIds.value = new Set()
    savingKb.value = false
    saveKbError.value = null
  }

  return {
    knowledgeBases,
    kbMeta,
    kbLoading,
    kbError,
    kbPage,
    creatingKb,
    createKbError,
    activeKnowledgeBase,
    documents,
    docMeta,
    docLoading,
    docError,
    docPage,
    docStatusFilter,
    uploading,
    uploadError,
    deletingIds,
    retryingIds,
    savingKb,
    saveKbError,
    loadKnowledgeBases,
    createKnowledgeBase,
    loadKnowledgeBase,
    saveKnowledgeBase,
    loadDocuments,
    uploadDocumentToKb,
    deleteDoc,
    retryDoc,
    cancelRequests,
    clear,
  }
}
