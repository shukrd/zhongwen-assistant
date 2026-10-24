import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import './App.css'

const API_BASE = import.meta.env.VITE_API_BASE ?? 'http://localhost:8000'

type Gender = 'female' | 'male'

type Assistant = {
  gender: Gender
  name: string
  voice_id: string
  self_facts: string[]
  created_at: string
}

type UserProfile = {
  id: string
  level: string
  notes: string[]
  interests: string[]
  display_name: string | null
}

type MeResponse = {
  assistant: Assistant | null
  user: UserProfile
  needs_onboarding: boolean
}

type ChatMessage = {
  role: 'user' | 'assistant'
  content: string
}

async function readError(res: Response): Promise<string> {
  try {
    const data = (await res.json()) as { detail?: string }
    if (typeof data.detail === 'string') return data.detail
  } catch {
    /* ignore */
  }
  return `HTTP ${res.status}`
}

function App() {
  const [loadingMe, setLoadingMe] = useState(true)
  const [assistant, setAssistant] = useState<Assistant | null>(null)
  const [user, setUser] = useState<UserProfile | null>(null)
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [draft, setDraft] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    let cancelled = false
    ;(async () => {
      try {
        const res = await fetch(`${API_BASE}/me`)
        if (!res.ok) throw new Error(await readError(res))
        const data = (await res.json()) as MeResponse
        if (cancelled) return
        setAssistant(data.assistant)
        setUser(data.user)
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : 'Failed to load profile')
        }
      } finally {
        if (!cancelled) setLoadingMe(false)
      }
    })()
    return () => {
      cancelled = true
    }
  }, [])

  async function chooseGender(gender: Gender) {
    setBusy(true)
    setError(null)
    try {
      const res = await fetch(`${API_BASE}/onboarding`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ gender }),
      })
      if (!res.ok) throw new Error(await readError(res))
      const data = (await res.json()) as {
        assistant: Assistant
        user: UserProfile
        greeting: string | null
        created: boolean
      }
      setAssistant(data.assistant)
      setUser(data.user)
      if (data.greeting) {
        setMessages([{ role: 'assistant', content: data.greeting }])
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Onboarding failed')
    } finally {
      setBusy(false)
    }
  }

  async function onSubmit(e: FormEvent) {
    e.preventDefault()
    const text = draft.trim()
    if (!text || !assistant || !user) return

    const nextHistory = [...messages, { role: 'user' as const, content: text }]
    setMessages(nextHistory)
    setDraft('')
    setBusy(true)
    setError(null)

    try {
      const res = await fetch(`${API_BASE}/chat`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          message: text,
          level: user.level,
          history: messages,
        }),
      })
      if (!res.ok) throw new Error(await readError(res))
      const data = (await res.json()) as { reply: string }
      setMessages([...nextHistory, { role: 'assistant', content: data.reply }])
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Chat failed')
      setMessages(messages)
      setDraft(text)
    } finally {
      setBusy(false)
    }
  }

  if (loadingMe) {
    return (
      <main className="app">
        <p className="muted">Loading…</p>
      </main>
    )
  }

  if (!assistant) {
    return (
      <main className="app">
        <h1>zhongwen-assistant</h1>
        <p className="tagline">Choose your tutor’s gender. We’ll pick a Chinese name.</p>
        <div className="gender-row">
          <button type="button" disabled={busy} onClick={() => chooseGender('female')}>
            Female
          </button>
          <button type="button" disabled={busy} onClick={() => chooseGender('male')}>
            Male
          </button>
        </div>
        {busy && <p className="muted">Creating assistant…</p>}
        {error && <p className="error">{error}</p>}
      </main>
    )
  }

  return (
    <main className="app chat">
      <header className="chat-header">
        <h1>{assistant.name}</h1>
        <p className="tagline">
          {assistant.gender === 'female' ? '女' : '男'} · {user?.level.toUpperCase() ?? 'HSK1'}
        </p>
      </header>

      <div className="transcript" aria-live="polite">
        {messages.length === 0 && (
          <p className="muted">Say 你好 to start practicing.</p>
        )}
        {messages.map((m, i) => (
          <div key={`${m.role}-${i}`} className={`bubble ${m.role}`}>
            {m.content}
          </div>
        ))}
      </div>

      <form className="composer" onSubmit={onSubmit}>
        <input
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          placeholder="输入中文…"
          disabled={busy}
          required
        />
        <button type="submit" disabled={busy || !draft.trim()}>
          {busy ? '…' : 'Send'}
        </button>
      </form>

      {error && <p className="error">{error}</p>}
    </main>
  )
}

export default App
