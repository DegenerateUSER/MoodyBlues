import { useState, useEffect } from 'react'
import {
  getSession,
  getSettings,
  updateSettings,
  getTenant,
  updateTenant,
  getVoices,
  getTools,
} from '../api'
import { HiCheck, HiArrowPath } from 'react-icons/hi2'

export default function SettingsPage() {
  const [settings, setSettings] = useState({
    tts_voice: '',
    default_region: '',
    default_resource_group: '',
    system_prompt: '',
    disabled_tools: [],
  })
  const [voices, setVoices] = useState([])
  const [tools, setTools] = useState([])
  const [tenant, setTenant] = useState({
    name: '',
    azure_subscription_id: '',
    allowed_resource_groups: [],
  })
  const [role, setRole] = useState('viewer')
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [saved, setSaved] = useState(false)
  const [error, setError] = useState(null)

  useEffect(() => {
    loadData()
  }, [])

  async function loadData() {
    setLoading(true)
    try {
      const [sessionRes, settingsRes, tenantRes, toolsRes] = await Promise.all([
        getSession(),
        getSettings(),
        getTenant(),
        getTools(),
      ])
      setRole(sessionRes.data.role)
      setSettings(settingsRes.data)
      setTenant(tenantRes.data)
      setTools(toolsRes.data.tools || [])
      getVoices()
        .then((response) => setVoices(response.data.voices || []))
        .catch(() => setVoices([]))
    } catch (e) {
      setError(e.response?.data?.error || e.message)
    } finally {
      setLoading(false)
    }
  }

  async function handleSave() {
    setSaving(true)
    setSaved(false)
    setError(null)
    try {
      const requests = [updateSettings(settings)]
      if (role === 'owner') requests.push(updateTenant(tenant))
      await Promise.all(requests)
      setSaved(true)
      setTimeout(() => setSaved(false), 3000)
    } catch (e) {
      setError(e.response?.data?.error || e.message)
    } finally {
      setSaving(false)
    }
  }

  function handleChange(key, value) {
    setSettings((prev) => ({ ...prev, [key]: value }))
  }

  const canEditSettings = role === 'admin' || role === 'owner'

  function toggleTool(toolName) {
    setSettings((prev) => {
      const disabled = prev.disabled_tools || []
      if (disabled.includes(toolName)) {
        return { ...prev, disabled_tools: disabled.filter((t) => t !== toolName) }
      } else {
        return { ...prev, disabled_tools: [...disabled, toolName] }
      }
    })
  }

  if (loading) {
    return (
      <div className="flex items-center justify-center h-full">
        <span className="loading loading-spinner loading-lg text-primary" />
      </div>
    )
  }

  return (
    <div className="flex flex-col h-full">
      {/* Header */}
      <div className="flex items-center justify-between px-6 py-3 border-b border-base-300 bg-base-200/50">
        <h2 className="text-lg font-semibold">Settings</h2>
        <div className="flex items-center gap-2">
          <button className="btn btn-sm btn-ghost" onClick={loadData}>
            <HiArrowPath className="w-4 h-4" />
            Reload
          </button>
          <button
            className={`btn btn-sm ${saved ? 'btn-success' : 'btn-primary'}`}
            onClick={handleSave}
            disabled={saving || !canEditSettings}
          >
            {saving ? (
              <span className="loading loading-spinner loading-xs" />
            ) : saved ? (
              <>
                <HiCheck className="w-4 h-4" /> Saved
              </>
            ) : (
              'Save Changes'
            )}
          </button>
        </div>
      </div>

      {/* Content */}
      <div className="flex-1 overflow-y-auto p-6 space-y-6 max-w-3xl">
        {error && (
          <div className="alert alert-error">
            <span>{error}</span>
          </div>
        )}

        {/* TTS Voice */}
        <div className="form-control">
          <label className="label">
            <span className="label-text font-medium">TTS Voice</span>
          </label>
          <select
            className="select select-bordered w-full"
            value={settings.tts_voice}
            disabled={!canEditSettings}
            onChange={(e) => handleChange('tts_voice', e.target.value)}
          >
            {voices.length === 0 && settings.tts_voice && (
              <option value={settings.tts_voice}>{settings.tts_voice}</option>
            )}
            {voices.map((v) => (
              <option key={v.name} value={v.name}>
                {v.name} — {v.gender} ({v.locale})
              </option>
            ))}
          </select>
          <label className="label">
            <span className="label-text-alt text-base-content/50">
              Neural voice used for text-to-speech responses
            </span>
          </label>
        </div>

        {/* Default Region */}
        <div className="form-control">
          <label className="label">
            <span className="label-text font-medium">Default Azure Region</span>
          </label>
          <input
            type="text"
            className="input input-bordered w-full"
            placeholder="e.g. eastus, westeurope, centralindia"
            value={settings.default_region}
            disabled={!canEditSettings}
            onChange={(e) => handleChange('default_region', e.target.value)}
          />
        </div>

        {/* Default Resource Group */}
        <div className="form-control">
          <label className="label">
            <span className="label-text font-medium">
              Default Resource Group
            </span>
          </label>
          <input
            type="text"
            className="input input-bordered w-full"
            placeholder="e.g. my-resource-group"
            value={settings.default_resource_group}
            disabled={!canEditSettings}
            onChange={(e) =>
              handleChange('default_resource_group', e.target.value)
            }
          />
        </div>

        {/* System Prompt */}
        <div className="form-control">
          <label className="label">
            <span className="label-text font-medium">System Prompt</span>
          </label>
          <textarea
            className="textarea textarea-bordered w-full h-48 font-mono text-sm"
            placeholder="Custom system prompt for the agent…"
            value={settings.system_prompt}
            disabled={!canEditSettings}
            onChange={(e) => handleChange('system_prompt', e.target.value)}
          />
          <label className="label">
            <span className="label-text-alt text-base-content/50">
              Adds tenant-specific behavior. Security rules cannot be overridden.
            </span>
          </label>
        </div>

        {/* Tool Toggles */}
        <div>
          <h3 className="text-sm font-medium mb-3">Agent Tools</h3>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
            {tools.map((tool) => (
              <label
                key={tool.name}
                className="flex items-start gap-3 p-3 rounded-lg bg-base-200 cursor-pointer hover:bg-base-300 transition-colors"
              >
                <input
                  type="checkbox"
                  className="checkbox checkbox-primary checkbox-sm mt-0.5"
                  checked={!(settings.disabled_tools || []).includes(tool.name)}
                  disabled={!canEditSettings}
                  onChange={() => toggleTool(tool.name)}
                />
                <div className="min-w-0">
                  <div className="text-sm font-mono">{tool.name}</div>
                  <div className="text-xs text-base-content/50 mt-0.5 truncate">
                    {tool.description}
                  </div>
                </div>
              </label>
            ))}
          </div>
        </div>

        {/* Tenant Azure scope */}
        <div className="border-t border-base-300 pt-6 space-y-4">
          <h3 className="font-medium">Tenant Azure Scope</h3>
          <input
            className="input input-bordered w-full"
            value={tenant.azure_subscription_id || ''}
            placeholder="Azure subscription UUID"
            disabled={role !== 'owner'}
            onChange={(event) =>
              setTenant((current) => ({
                ...current,
                azure_subscription_id: event.target.value,
              }))
            }
          />
          <textarea
            className="textarea textarea-bordered w-full h-24 font-mono text-sm"
            value={(tenant.allowed_resource_groups || []).join('\n')}
            placeholder={'One allowed resource group per line\nUse * only intentionally'}
            disabled={role !== 'owner'}
            onChange={(event) =>
              setTenant((current) => ({
                ...current,
                allowed_resource_groups: event.target.value
                  .split('\n')
                  .map((value) => value.trim())
                  .filter(Boolean),
              }))
            }
          />
          <p className="text-xs text-base-content/50">
            Empty denies Azure access. Only owners can change tenant scope.
          </p>
        </div>
      </div>
    </div>
  )
}
