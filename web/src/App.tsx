import { useState } from 'react'
import type { FormEvent } from 'react'
import './App.css'

const API_BASE = import.meta.env.VITE_API_BASE ?? 'http://localhost:8000'

type ChatResponse = {
  reply: string
  pinyin: string | null
  level: string
  stub: boolean
}

function App() {
  const [message, setMessage] = useState('')
  const [level, setLevel] = useState('hsk1')
  const [reply, setReply] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)

  async function onSubmit(e: FormEvent) {
    e.preventDefault()
    setLoading(true)
    setError(null)
    try {
      const res = await fetch(`${API_BASE}/chat`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ message, level }),
      })
      if (!res.ok) {
        throw new Error(`HTTP ${res.status}`)
      }
      const data = (await res.json()) as ChatResponse
      setReply(data.reply)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Request failed')
    } finally {
      setLoading(false)
    }
  }

  return (
    <main className="app">
      <h1>zhongwen-assistant</h1>
      <p className="tagline">Stub UI → FastAPI <code>/chat</code></p>

      <form onSubmit={onSubmit}>
        <label>
          Level
          <select value={level} onChange={(e) => setLevel(e.target.value)}>
            <option value="hsk1">HSK 1</option>
            <option value="hsk2">HSK 2</option>
            <option value="hsk3">HSK 3</option>
            <option value="hsk4">HSK 4</option>
          </select>
        </label>
        <label>
          Message
          <input
            value={message}
            onChange={(e) => setMessage(e.target.value)}
            placeholder="你好"
            required
          />
        </label>
        <button type="submit" disabled={loading}>
          {loading ? '…' : 'Send'}
        </button>
      </form>

      {reply && <p className="reply">{reply}</p>}
      {error && <p className="error">{error}</p>}
    </main>
  )
}

export default App
