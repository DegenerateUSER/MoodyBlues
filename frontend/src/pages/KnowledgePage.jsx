import { useState, useEffect, useCallback } from 'react'
import { useDropzone } from 'react-dropzone'
import {
  getSession,
  getKnowledge,
  uploadKnowledge,
  deleteKnowledge,
} from '../api'
import {
  HiOutlineDocumentText,
  HiOutlineTrash,
  HiOutlineCloudArrowUp,
  HiOutlineArrowPath,
} from 'react-icons/hi2'

export default function KnowledgePage() {
  const [docs, setDocs] = useState([])
  const [stats, setStats] = useState({ total_chunks: 0, total_documents: 0 })
  const [loading, setLoading] = useState(true)
  const [uploading, setUploading] = useState(false)
  const [uploadProgress, setUploadProgress] = useState(0)
  const [error, setError] = useState(null)
  const [success, setSuccess] = useState(null)
  const [canWrite, setCanWrite] = useState(false)

  const loadDocs = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [res, session] = await Promise.all([getKnowledge(), getSession()])
      setCanWrite(['operator', 'admin', 'owner'].includes(session.data.role))
      setDocs(res.data.documents || [])
      setStats({
        total_chunks: res.data.total_chunks || 0,
        total_documents: res.data.total_documents || 0,
      })
    } catch (e) {
      setError(e.response?.data?.error || e.message)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    // External API state is intentionally loaded once after mount.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    loadDocs()
  }, [loadDocs])

  const onDrop = useCallback(
    async (acceptedFiles, rejectedFiles) => {
      if (rejectedFiles.length) {
        setError('A file was rejected. Use PDF, TXT, or MD up to 10 MB.')
        return
      }
      if (acceptedFiles.length === 0) return

      setUploading(true)
      setUploadProgress(0)
      setError(null)
      setSuccess(null)

      try {
        for (const file of acceptedFiles) {
          await uploadKnowledge(file, (progressEvent) => {
            const pct = progressEvent.total
              ? Math.round((progressEvent.loaded * 100) / progressEvent.total)
              : 0
            setUploadProgress(pct)
          })
        }
        setSuccess(
          `${acceptedFiles.length} file(s) uploaded successfully`,
        )
        setTimeout(() => setSuccess(null), 3000)
        loadDocs()
      } catch (e) {
        setError(e.response?.data?.error || e.message)
      } finally {
        setUploading(false)
        setUploadProgress(0)
      }
    },
    [loadDocs],
  )

  const handleDelete = async (docId, filename) => {
    if (!confirm(`Delete "${filename}"?`)) return

    try {
      await deleteKnowledge(docId)
      setSuccess(`Deleted "${filename}"`)
      setTimeout(() => setSuccess(null), 3000)
      loadDocs()
    } catch (e) {
      setError(e.response?.data?.error || e.message)
    }
  }

  const { getRootProps, getInputProps, isDragActive } = useDropzone({
    onDrop,
    accept: {
      'application/pdf': ['.pdf'],
      'text/plain': ['.txt'],
      'text/markdown': ['.md'],
    },
    disabled: uploading || !canWrite,
    maxSize: 10 * 1024 * 1024,
    maxFiles: 5,
  })

  return (
    <div className="flex flex-col h-full">
      {/* Header */}
      <div className="flex items-center justify-between px-6 py-3 border-b border-base-300 bg-base-200/50">
        <div className="flex items-center gap-3">
          <h2 className="text-lg font-semibold">Knowledge Base</h2>
          <div className="badge badge-sm badge-ghost">
            {stats.total_documents} docs • {stats.total_chunks} chunks
          </div>
        </div>
        <button className="btn btn-sm btn-ghost" onClick={loadDocs}>
          <HiOutlineArrowPath className="w-4 h-4" />
          Refresh
        </button>
      </div>

      {/* Content */}
      <div className="flex-1 overflow-y-auto p-6 space-y-6 max-w-3xl">
        {error && (
          <div className="alert alert-error">
            <span>{error}</span>
          </div>
        )}
        {success && (
          <div className="alert alert-success">
            <span>{success}</span>
          </div>
        )}

        {/* Upload area */}
        <div
          {...getRootProps()}
          className={`border-2 border-dashed rounded-xl p-8 text-center cursor-pointer transition-colors ${
            isDragActive
              ? 'border-primary bg-primary/5'
              : 'border-base-300 hover:border-primary/50'
          } ${uploading || !canWrite ? 'opacity-50 cursor-not-allowed' : ''}`}
        >
          <input {...getInputProps()} />
          <HiOutlineCloudArrowUp className="w-12 h-12 mx-auto mb-3 text-base-content/30" />
          {!canWrite ? (
            <p className="text-sm">Viewer access is read-only.</p>
          ) : uploading ? (
            <div>
              <p className="font-medium">Uploading…</p>
              <progress
                className="progress progress-primary w-48 mt-2"
                value={uploadProgress}
                max="100"
              />
              <p className="text-sm text-base-content/50 mt-1">
                {uploadProgress}%
              </p>
            </div>
          ) : isDragActive ? (
            <p className="font-medium text-primary">Drop files here…</p>
          ) : (
            <div>
              <p className="font-medium">
                Drag & drop files here, or click to browse
              </p>
              <p className="text-sm text-base-content/50 mt-1">
                Supports PDF, TXT, and MD files
              </p>
            </div>
          )}
        </div>

        {/* Document list */}
        {loading ? (
          <div className="flex justify-center py-8">
            <span className="loading loading-spinner loading-lg text-primary" />
          </div>
        ) : docs.length === 0 ? (
          <div className="text-center py-8 text-base-content/40">
            <HiOutlineDocumentText className="w-12 h-12 mx-auto mb-3" />
            <p className="font-medium">No documents indexed yet</p>
            <p className="text-sm mt-1">
              Upload files to build your knowledge base
            </p>
          </div>
        ) : (
          <div className="space-y-2">
            <h3 className="text-sm font-medium text-base-content/50">
              Indexed Documents
            </h3>
            {docs.map((doc) => (
              <div
                key={doc.doc_id}
                className="flex items-center justify-between p-3 rounded-lg bg-base-200 hover:bg-base-300 transition-colors"
              >
                <div className="flex items-center gap-3 min-w-0">
                  <HiOutlineDocumentText className="w-5 h-5 text-primary flex-shrink-0" />
                  <div className="min-w-0">
                    <div className="text-sm font-medium truncate">
                      {doc.filename}
                    </div>
                    <div className="text-xs text-base-content/50">
                      {doc.file_type} • {doc.total_chunks} chunk
                      {doc.total_chunks !== 1 ? 's' : ''}
                    </div>
                  </div>
                </div>
                <button
                  className="btn btn-ghost btn-sm text-error"
                  onClick={() => handleDelete(doc.doc_id, doc.filename)}
                  disabled={!canWrite}
                  title="Delete document"
                >
                  <HiOutlineTrash className="w-4 h-4" />
                </button>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}
