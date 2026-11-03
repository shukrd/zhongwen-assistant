import { useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import './App.css'

const API_BASE = import.meta.env.VITE_API_BASE ?? 'http://localhost:8000'

type Gender = 'female' | 'male'
type HskLevel = 'hsk1' | 'hsk2' | 'hsk3'

const HSK_OPTIONS: HskLevel[] = ['hsk1', 'hsk2', 'hsk3']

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

type ChatSegment = {
  text: string
  pinyin: string | null
  highlight: boolean
}

type ChatMessage = {
  role: 'user' | 'assistant'
  content: string
  pinyin?: string | null
  segments?: ChatSegment[] | null
}

type AddedFacts = {
  user_notes: string[]
  user_interests: string[]
  assistant_self_facts: string[]
}

type MicState = 'idle' | 'recording' | 'uploading' | 'error'

const MIC_MIME_CANDIDATES = [
  'audio/webm;codecs=opus',
  'audio/webm',
  'audio/mp4',
  'audio/ogg;codecs=opus',
  'audio/ogg',
]

function pickRecorderMime(): string {
  if (typeof MediaRecorder === 'undefined' || !MediaRecorder.isTypeSupported) {
    return ''
  }
  return MIC_MIME_CANDIDATES.find((t) => MediaRecorder.isTypeSupported(t)) ?? ''
}

function extensionForMime(mime: string): string {
  const base = mime.split(';', 1)[0].trim().toLowerCase()
  if (base.includes('mp4') || base.includes('m4a')) return 'mp4'
  if (base.includes('ogg')) return 'ogg'
  if (base.includes('mpeg') || base.includes('mp3')) return 'mp3'
  if (base.includes('wav')) return 'wav'
  return 'webm'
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

function levelLabel(level: string | undefined): string {
  return (level || 'hsk1').toUpperCase()
}

function AssistantBubbleText({
  content,
  segments,
}: {
  content: string
  segments?: ChatSegment[] | null
}) {
  if (segments?.length) {
    return (
      <div className="bubble-text">
        {segments.map((seg, i) =>
          seg.highlight ? (
            <mark key={i} className="word-new" title={seg.pinyin ?? undefined}>
              {seg.text}
            </mark>
          ) : (
            <span key={i}>{seg.text}</span>
          ),
        )}
      </div>
    )
  }
  return <div className="bubble-text">{content}</div>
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
  const [sttError, setSttError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [micState, setMicState] = useState<MicState>('idle')
  const [playingIndex, setPlayingIndex] = useState<number | null>(null)
  const [sessionSummary, setSessionSummary] = useState<string | null>(null)
  const [awaitingNewSession, setAwaitingNewSession] = useState(false)
  // iOS/Safari: Audio.play() / getUserMedia need a prior user gesture.
  const userGestureRef = useRef(false)
  const audioRef = useRef<HTMLAudioElement | null>(null)
  const objectUrlRef = useRef<string | null>(null)
  const mediaRecorderRef = useRef<MediaRecorder | null>(null)
  const mediaStreamRef = useRef<MediaStream | null>(null)
  const recordChunksRef = useRef<BlobPart[]>([])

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

  function releaseMic() {
    const recorder = mediaRecorderRef.current
    if (recorder) {
      // Drop handlers so a forced stop during cleanup does not POST /stt.
      recorder.ondataavailable = null
      recorder.onerror = null
      recorder.onstop = null
      if (recorder.state !== 'inactive') {
        try {
          recorder.stop()
        } catch {
          /* ignore */
        }
      }
    }
    mediaRecorderRef.current = null
    if (mediaStreamRef.current) {
      for (const track of mediaStreamRef.current.getTracks()) {
        track.stop()
      }
      mediaStreamRef.current = null
    }
    recordChunksRef.current = []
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
      releaseMic()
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

  async function setLevel(next: HskLevel) {
    if (!user || user.level === next) return
    markUserGesture()
    setBusy(true)
    setError(null)
    try {
      const res = await fetch(`${API_BASE}/me`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ level: next }),
      })
      if (!res.ok) throw new Error(await readError(res))
      const data = (await res.json()) as MeResponse
      setUser(data.user)
      if (data.assistant) setAssistant(data.assistant)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update level')
    } finally {
      setBusy(false)
    }
  }

  async function sendChatMessage(text: string) {
    if (!text || !assistant || !user || !sessionId) return

    const prevMessages = messages
    const nextHistory = [...messages, { role: 'user' as const, content: text }]
    setMessages(nextHistory)
    setDraft('')
    setBusy(true)
    setError(null)
    setTtsError(null)
    setSttError(null)

    try {
      const res = await fetch(`${API_BASE}/chat`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          session_id: sessionId,
          message: text,
        }),
      })
      if (!res.ok) throw new Error(await readError(res))
      const data = (await res.json()) as {
        reply: string
        pinyin?: string | null
        segments?: ChatSegment[] | null
        level?: string
      }
      if (data.level && user.level !== data.level) {
        setUser({ ...user, level: data.level })
      }
      const withReply = [
        ...nextHistory,
        {
          role: 'assistant' as const,
          content: data.reply,
          pinyin: data.pinyin ?? null,
          segments: data.segments ?? null,
        },
      ]
      setMessages(withReply)
      // Autoplay only after a user gesture (Send / mic stop counts). Failures stay in ttsError.
      void playAssistantText(data.reply, withReply.length - 1, { auto: true })
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Chat failed')
      setMessages(prevMessages)
      setDraft(text)
    } finally {
      setBusy(false)
    }
  }

  async function uploadAndSendRecording(blob: Blob, mimeType: string) {
    setMicState('uploading')
    setSttError(null)
    setError(null)
    try {
      const ext = extensionForMime(mimeType || blob.type)
      const form = new FormData()
      form.append('audio', blob, `recording.${ext}`)
      if (sessionId) {
        form.append('session_id', sessionId)
      }
      const res = await fetch(`${API_BASE}/stt`, {
        method: 'POST',
        body: form,
      })
      if (!res.ok) throw new Error(await readError(res))
      const data = (await res.json()) as { text: string; raw_text?: string }
      const text = (data.text || '').trim()
      if (!text) throw new Error('空的识别结果')
      setDraft(text)
      setMicState('idle')
      await sendChatMessage(text)
    } catch (err) {
      setMicState('error')
      setSttError(err instanceof Error ? err.message : 'STT failed')
    }
  }

  async function startRecording() {
    if (micState === 'recording' || micState === 'uploading' || busy) return
    if (typeof MediaRecorder === 'undefined') {
      setMicState('error')
      setSttError('此浏览器不支持录音')
      return
    }
    markUserGesture()
    setSttError(null)
    setError(null)
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      mediaStreamRef.current = stream
      const mimeType = pickRecorderMime()
      const recorder = mimeType
        ? new MediaRecorder(stream, { mimeType })
        : new MediaRecorder(stream)
      mediaRecorderRef.current = recorder
      recordChunksRef.current = []
      recorder.ondataavailable = (ev) => {
        if (ev.data.size > 0) recordChunksRef.current.push(ev.data)
      }
      recorder.onerror = () => {
        releaseMic()
        setMicState('error')
        setSttError('录音失败')
      }
      recorder.onstop = () => {
        const usedMime = recorder.mimeType || mimeType || 'audio/webm'
        const chunks = recordChunksRef.current
        recordChunksRef.current = []
        if (mediaStreamRef.current) {
          for (const track of mediaStreamRef.current.getTracks()) {
            track.stop()
          }
          mediaStreamRef.current = null
        }
        mediaRecorderRef.current = null
        const blob = new Blob(chunks, { type: usedMime })
        if (!blob.size) {
          setMicState('error')
          setSttError('录音为空')
          return
        }
        void uploadAndSendRecording(blob, usedMime)
      }
      recorder.start()
      setMicState('recording')
    } catch (err) {
      releaseMic()
      setMicState('error')
      const msg = err instanceof Error ? err.message : '无法使用麦克风'
      setSttError(msg.includes('NotAllowed') || msg.includes('Permission')
        ? '需要麦克风权限'
        : msg)
    }
  }

  function stopRecording() {
    const recorder = mediaRecorderRef.current
    if (!recorder || recorder.state === 'inactive') return
    try {
      recorder.stop()
    } catch {
      releaseMic()
      setMicState('error')
      setSttError('停止录音失败')
    }
  }

  function toggleRecording() {
    if (micState === 'recording') {
      stopRecording()
      return
    }
    if (micState === 'uploading') return
    void startRecording()
  }

  async function endSession() {
    if (!sessionId) return
    markUserGesture()
    releaseMic()
    setMicState('idle')
    stopAudio()
    setBusy(true)
    setError(null)
    setTtsError(null)
    setSttError(null)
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
    if (!text || busy || micState === 'recording' || micState === 'uploading') return
    markUserGesture()
    await sendChatMessage(text)
  }

  const micBusy = micState === 'recording' || micState === 'uploading'
  const composerLocked = busy || micBusy
  const currentLevel = (user?.level || 'hsk1').toLowerCase() as HskLevel

  function micLabel(): string {
    if (micState === 'recording') return '停止'
    if (micState === 'uploading') return '…'
    return '说'
  }

  function LevelPicker({ disabled }: { disabled?: boolean }) {
    return (
      <div className="level-picker" role="group" aria-label="HSK level">
        <span className="level-label">水平</span>
        {HSK_OPTIONS.map((lvl) => (
          <button
            key={lvl}
            type="button"
            className={`level-btn${currentLevel === lvl ? ' active' : ''}`}
            aria-pressed={currentLevel === lvl}
            disabled={disabled || busy}
            onClick={() => void setLevel(lvl)}
          >
            {lvl.toUpperCase()}
          </button>
        ))}
      </div>
    )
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
          {assistant.gender === 'female' ? '女' : '男'} · {levelLabel(user?.level)}
        </p>
        <LevelPicker />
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
              {assistant.gender === 'female' ? '女' : '男'} · {levelLabel(user?.level)}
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
        <LevelPicker disabled={micBusy} />
      </header>

      <div className="transcript" aria-live="polite">
        {messages.length === 0 && (
          <p className="muted">Say 你好 to start practicing.</p>
        )}
        {messages.map((m, i) => (
          <div key={`${m.role}-${i}`} className={`bubble ${m.role}`}>
            {m.role === 'assistant' ? (
              <AssistantBubbleText content={m.content} segments={m.segments} />
            ) : (
              <div className="bubble-text">{m.content}</div>
            )}
            {m.role === 'assistant' && m.pinyin && (
              <div className="bubble-pinyin">{m.pinyin}</div>
            )}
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
          disabled={composerLocked}
        />
        <button
          type="button"
          className={`mic${micState === 'recording' ? ' recording' : ''}`}
          disabled={busy || micState === 'uploading'}
          aria-label={micState === 'recording' ? '停止录音' : '语音输入'}
          aria-pressed={micState === 'recording'}
          onClick={toggleRecording}
        >
          {micLabel()}
        </button>
        <button type="submit" disabled={composerLocked || !draft.trim()}>
          {busy ? '…' : 'Send'}
        </button>
      </form>

      {sttError && (
        <p className="error stt-error" role="status">
          说：{sttError}
        </p>
      )}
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
