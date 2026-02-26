import { useState, useEffect } from 'react'
import { getSettings, updateSettings, getVoices, getTools } from '../api'
import { HiCheck, HiArrowPath } from 'react-icons/hi2'

export default function SettingsPage() {
  const [settings, setSettings] = useState({
    tts_voice: '',
    default_region: '',
    default_resource_group: '',
    system_prompt: '',
    enabled_tools: [],
  })
  const [voices, setVoices] = useState([])
  const [tools, setTools] = useState([])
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
      const [settingsRes, voicesRes, toolsRes] = await Promise.all([
        getSettings(),
        getVoices(),
        getTools(),
      ])
      setSettings(settingsRes.data)
      setVoices(voicesRes.data.voices || [])
      setTools(toolsRes.data.tools || [])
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
      await updateSettings(settings)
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

  function toggleTool(toolName) {
    setSettings((prev) => {
      const enabled = prev.enabled_tools || []
      if (enabled.includes(toolName)) {
        return { ...prev, enabled_tools: enabled.filter((t) => t !== toolName) }
      } else {
        return { ...prev, enabled_tools: [...enabled, toolName] }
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
            disabled={saving}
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
            onChange={(e) => handleChange('tts_voice', e.target.value)}
          >
            {voices.map((v) => (
              <option key={v.ShortName || v} value={v.ShortName || v}>
                {v.ShortName || v} — {v.Gender || ''}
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
            onChange={(e) => handleChange('system_prompt', e.target.value)}
          />
          <label className="label">
            <span className="label-text-alt text-base-content/50">
              Overrides the default system prompt. Leave empty to use the default.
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
                  checked={(settings.enabled_tools || []).includes(tool.name)}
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
      </div>
    </div>
  )
}
