import { useEffect, useRef, useState } from 'react'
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

type SessionMessage = {
  id?: number
  role: 'user' | 'assistant'
  content: string
  created_at?: string
}

type Session = {
  id: string
  user_id: string
  started_at: string
  ended_at: string | null
  messages?: SessionMessage[]
}

type MeResponse = {
  assistant: Assistant | null
  user: UserProfile
  needs_onboarding: boolean
  active_session: Session | null
}

type ChatMessage = {
  role: 'user' | 'assistant'
  content: string
}

type AddedFacts = {
  user_notes: string[]
  user_interests: string[]
  assistant_self_facts: string[]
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

function messagesFromSession(session: Session | null | undefined): ChatMessage[] {
  if (!session?.messages?.length) return []
  return session.messages
    .filter((m) => m.role === 'user' || m.role === 'assistant')
    .map((m) => ({ role: m.role, content: m.content }))
}

function summarizeAdded(added: AddedFacts): string {
  const parts: string[] = []
  if (added.user_notes.length) parts.push(`关于你：${added.user_notes.join('、')}`)
  if (added.user_interests.length) parts.push(`兴趣：${added.user_interests.join('、')}`)
  if (added.assistant_self_facts.length) {
    parts.push(`关于助手：${added.assistant_self_facts.join('、')}`)
  }
  return parts.length ? parts.join(' · ') : '这次没有新的长期记忆。'
}

function App() {
  const [loadingMe, setLoadingMe] = useState(true)
  const [assistant, setAssistant] = useState<Assistant | null>(null)
  const [user, setUser] = useState<UserProfile | null>(null)
  const [sessionId, setSessionId] = useState<string | null>(null)
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [draft, setDraft] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [ttsError, setTtsError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [playingIndex, setPlayingIndex] = useState<number | null>(null)
  const [sessionSummary, setSessionSummary] = useState<string | null>(null)
  const [awaitingNewSession, setAwaitingNewSession] = useState(false)
  // iOS/Safari: Audio.play() needs a prior user gesture in the session.
  const userGestureRef = useRef(false)
  const audioRef = useRef<HTMLAudioElement | null>(null)
  const objectUrlRef = useRef<string | null>(null)

  function markUserGesture() {
    userGestureRef.current = true
  }

  function stopAudio() {
    if (audioRef.current) {
      audioRef.current.pause()
      audioRef.current = null
    }
    if (objectUrlRef.current) {
      URL.revokeObjectURL(objectUrlRef.current)
      objectUrlRef.current = null
    }
    setPlayingIndex(null)
  }

  async function playAssistantText(text: string, index: number, opts?: { auto?: boolean }) {
    if (!assistant || !text.trim()) return
    if (opts?.auto && !userGestureRef.current) return

    markUserGesture()
    setTtsError(null)
    stopAudio()
    setPlayingIndex(index)

    try {
      const res = await fetch(`${API_BASE}/tts`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          text,
          voice_id: assistant.voice_id,
        }),
      })
      if (!res.ok) throw new Error(await readError(res))
      const blob = await res.blob()
      const url = URL.createObjectURL(blob)
      objectUrlRef.current = url
      const audio = new Audio(url)
      audioRef.current = audio
      audio.onended = () => {
        stopAudio()
      }
      audio.onerror = () => {
        setTtsError('播放失败')
        stopAudio()
      }
      await audio.play()
    } catch (err) {
      setTtsError(err instanceof Error ? err.message : 'TTS failed')
      stopAudio()
    }
  }

  async function ensureSession(seed?: ChatMessage[]): Promise<Session> {
    const res = await fetch(`${API_BASE}/sessions`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        seed_messages: seed?.map((m) => ({ role: m.role, content: m.content })) ?? [],
      }),
    })
    if (!res.ok) throw new Error(await readError(res))
    const data = (await res.json()) as { session: Session; created: boolean }
    setSessionId(data.session.id)
    setMessages(messagesFromSession(data.session))
    setAwaitingNewSession(false)
    setSessionSummary(null)
    return data.session
  }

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
        if (data.assistant && data.active_session) {
          setSessionId(data.active_session.id)
          setMessages(messagesFromSession(data.active_session))
        } else if (data.assistant && !data.active_session) {
          setAwaitingNewSession(true)
        }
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
      stopAudio()
    }
  }, [])

  async function chooseGender(gender: Gender) {
    markUserGesture()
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
      const seed: ChatMessage[] = data.greeting
        ? [{ role: 'assistant', content: data.greeting }]
        : []
      await ensureSession(seed)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Onboarding failed')
    } finally {
      setBusy(false)
    }
  }

  async function startNewSession() {
    markUserGesture()
    setBusy(true)
    setError(null)
    try {
      await ensureSession()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to start session')
    } finally {
      setBusy(false)
    }
  }

  async function endSession() {
    if (!sessionId) return
    markUserGesture()
    stopAudio()
    setBusy(true)
    setError(null)
    setTtsError(null)
    try {
      const res = await fetch(`${API_BASE}/sessions/${sessionId}/end`, {
        method: 'POST',
      })
      if (!res.ok) throw new Error(await readError(res))
      const data = (await res.json()) as {
        assistant: Assistant
        user: UserProfile
        added: AddedFacts
      }
      setAssistant(data.assistant)
      setUser(data.user)
      setSessionSummary(summarizeAdded(data.added))
      setSessionId(null)
      setMessages([])
      setAwaitingNewSession(true)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'End session failed')
    } finally {
      setBusy(false)
    }
  }

  async function onSubmit(e: FormEvent) {
    e.preventDefault()
    const text = draft.trim()
    if (!text || !assistant || !user || !sessionId) return

    markUserGesture()
    const nextHistory = [...messages, { role: 'user' as const, content: text }]
    setMessages(nextHistory)
    setDraft('')
    setBusy(true)
    setError(null)
    setTtsError(null)

    try {
      const res = await fetch(`${API_BASE}/chat`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          session_id: sessionId,
          message: text,
          level: user.level,
        }),
      })
      if (!res.ok) throw new Error(await readError(res))
      const data = (await res.json()) as { reply: string }
      const withReply = [...nextHistory, { role: 'assistant' as const, content: data.reply }]
      setMessages(withReply)
      // Autoplay only after a user gesture (Send counts). Failures stay in ttsError.
      void playAssistantText(data.reply, withReply.length - 1, { auto: true })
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

  if (awaitingNewSession || !sessionId) {
    return (
      <main className="app">
        <h1>{assistant.name}</h1>
        <p className="tagline">
          {assistant.gender === 'female' ? '女' : '男'} · {user?.level.toUpperCase() ?? 'HSK1'}
        </p>
        {sessionSummary && (
          <p className="summary" role="status">
            已保存：{sessionSummary}
          </p>
        )}
        <button type="button" disabled={busy} onClick={startNewSession}>
          {busy ? '…' : '开始新会话'}
        </button>
        {error && <p className="error">{error}</p>}
      </main>
    )
  }

  return (
    <main className="app chat">
      <header className="chat-header">
        <div className="chat-header-row">
          <div>
            <h1>{assistant.name}</h1>
            <p className="tagline">
              {assistant.gender === 'female' ? '女' : '男'} ·{' '}
              {user?.level.toUpperCase() ?? 'HSK1'}
            </p>
          </div>
          <button
            type="button"
            className="end-session"
            disabled={busy}
            onClick={endSession}
          >
            结束会话
          </button>
        </div>
      </header>

      <div className="transcript" aria-live="polite">
        {messages.length === 0 && (
          <p className="muted">Say 你好 to start practicing.</p>
        )}
        {messages.map((m, i) => (
          <div key={`${m.role}-${i}`} className={`bubble ${m.role}`}>
            <div className="bubble-text">{m.content}</div>
            {m.role === 'assistant' && (
              <button
                type="button"
                className="listen"
                disabled={busy && playingIndex !== i}
                aria-label="听"
                aria-pressed={playingIndex === i}
                onClick={() => void playAssistantText(m.content, i)}
              >
                {playingIndex === i ? '…' : '听'}
              </button>
            )}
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

      {ttsError && (
        <p className="error tts-error" role="status">
          听：{ttsError}
        </p>
      )}
      {error && <p className="error">{error}</p>}
    </main>
  )
}

export default App
