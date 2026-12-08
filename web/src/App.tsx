import { useEffect, useRef, useState } from 'react'
import type { MutableRefObject, ReactNode } from 'react'
import './App.css'

const apiBaseEnv = import.meta.env.VITE_API_BASE
const API_BASE =
  apiBaseEnv === undefined || apiBaseEnv === null
    ? 'http://localhost:8000'
    : String(apiBaseEnv)

type Gender = 'female' | 'male'
type HskLevel = 'hsk1' | 'hsk2' | 'hsk3'

const HSK_OPTIONS: HskLevel[] = ['hsk1', 'hsk2', 'hsk3']

type UserProfile = {
  id: string
  level: string
  notes: string[]
  interests: string[]
  display_name: string | null
  gender: Gender | null
  voice_id: string | null
}

type MeResponse = {
  user: UserProfile
  needs_onboarding: boolean
}

type ListeningTopic = {
  id: string
  title: string
}

type ListeningQuestion = {
  prompt: string
  choices: string[]
  answer_index?: number | null
}

type ListeningAttempt = {
  score: number
  wrong_count: number
  play_count: number
  speed_used_slow: boolean
  answers: number[]
  created_at: string
}

type ListeningExercise = {
  id: string
  topic_id: string
  topic_title: string
  level: string
  text: string
  created_at: string
  questions: ListeningQuestion[]
  attempt: ListeningAttempt | null
}

type ListeningPlaybackRate = 1 | 0.9

const LISTENING_RATE_KEY = 'zw.listening.playbackRate'

function readListeningPlaybackRate(): ListeningPlaybackRate {
  try {
    const raw = localStorage.getItem(LISTENING_RATE_KEY)
    if (raw === '0.9') return 0.9
  } catch {
    /* ignore */
  }
  return 1
}

function writeListeningPlaybackRate(rate: ListeningPlaybackRate) {
  try {
    localStorage.setItem(LISTENING_RATE_KEY, rate === 0.9 ? '0.9' : '1')
  } catch {
    /* ignore */
  }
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

function levelLabel(level: string | undefined): string {
  return (level || 'hsk1').toUpperCase()
}

function formatExerciseTime(iso: string): string {
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  return d.toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })
}

function ListeningMode({
  busy,
  setBusy,
  error,
  setError,
  markUserGesture,
  stopAudio,
  audioRef,
  objectUrlRef,
  levelPicker,
}: {
  busy: boolean
  setBusy: (v: boolean) => void
  error: string | null
  setError: (v: string | null) => void
  markUserGesture: () => void
  stopAudio: () => void
  audioRef: MutableRefObject<HTMLAudioElement | null>
  objectUrlRef: MutableRefObject<string | null>
  levelPicker: ReactNode
}) {
  const [topics, setTopics] = useState<ListeningTopic[]>([])
  const [history, setHistory] = useState<ListeningExercise[]>([])
  const [current, setCurrent] = useState<ListeningExercise | null>(null)
  const [textVisible, setTextVisible] = useState(false)
  const [loadingLists, setLoadingLists] = useState(true)
  const [playing, setPlaying] = useState(false)
  const [audioError, setAudioError] = useState<string | null>(null)
  const [playbackRate, setPlaybackRate] = useState<ListeningPlaybackRate>(() =>
    readListeningPlaybackRate(),
  )
  const [speedUsedSlow, setSpeedUsedSlow] = useState(false)
  const [playCount, setPlayCount] = useState(0)
  const [selectedAnswers, setSelectedAnswers] = useState<(number | null)[]>([
    null,
    null,
    null,
  ])
  const [submitting, setSubmitting] = useState(false)

  const attemptDone = Boolean(current?.attempt)
  const hasQuiz = (current?.questions?.length ?? 0) === 3
  const quizVisible = hasQuiz && (playCount >= 1 || attemptDone)
  const canRevealText = attemptDone || !hasQuiz
  const allAnswered = selectedAnswers.every((a) => a !== null)

  function applyPlaybackRate(rate: ListeningPlaybackRate) {
    setPlaybackRate(rate)
    writeListeningPlaybackRate(rate)
    if (audioRef.current) audioRef.current.playbackRate = rate
    if (rate === 0.9 && !attemptDone) setSpeedUsedSlow(true)
  }

  async function refreshHistory(): Promise<ListeningExercise[]> {
    const res = await fetch(`${API_BASE}/listening`)
    if (!res.ok) throw new Error(await readError(res))
    const data = (await res.json()) as { items: ListeningExercise[] }
    setHistory(data.items)
    return data.items
  }

  useEffect(() => {
    let cancelled = false
    ;(async () => {
      try {
        const [topicsRes, listRes] = await Promise.all([
          fetch(`${API_BASE}/listening/topics`),
          fetch(`${API_BASE}/listening`),
        ])
        if (!topicsRes.ok) throw new Error(await readError(topicsRes))
        if (!listRes.ok) throw new Error(await readError(listRes))
        const topicsData = (await topicsRes.json()) as { topics: ListeningTopic[] }
        const listData = (await listRes.json()) as { items: ListeningExercise[] }
        if (cancelled) return
        setTopics(topicsData.topics)
        setHistory(listData.items)
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : 'Не удалось загрузить аудирование')
        }
      } finally {
        if (!cancelled) setLoadingLists(false)
      }
    })()
    return () => {
      cancelled = true
    }
  }, [setError])

  function resetAttemptState(exercise: ListeningExercise) {
    setPlaybackRate(readListeningPlaybackRate())
    setSpeedUsedSlow(Boolean(exercise.attempt?.speed_used_slow))
    setPlayCount(exercise.attempt?.play_count ?? 0)
    setSelectedAnswers(
      exercise.attempt ? exercise.attempt.answers.map((a) => a) : [null, null, null],
    )
    setTextVisible(Boolean(exercise.attempt) || (exercise.questions?.length ?? 0) !== 3)
    setAudioError(null)
  }

  async function playExerciseAudio(
    exerciseId: string,
    rate: ListeningPlaybackRate,
    opts?: { countTowardScore?: boolean },
  ) {
    markUserGesture()
    setAudioError(null)
    stopAudio()
    setPlaying(true)
    if (opts?.countTowardScore) {
      setPlayCount((n) => n + 1)
      if (rate === 0.9) setSpeedUsedSlow(true)
    }
    try {
      const res = await fetch(`${API_BASE}/listening/${exerciseId}/audio`)
      if (!res.ok) throw new Error(await readError(res))
      const blob = await res.blob()
      const url = URL.createObjectURL(blob)
      objectUrlRef.current = url
      const audio = new Audio(url)
      audio.playbackRate = rate
      audioRef.current = audio
      audio.onended = () => {
        setPlaying(false)
        stopAudio()
      }
      audio.onerror = () => {
        setAudioError('Ошибка воспроизведения')
        setPlaying(false)
        stopAudio()
      }
      await audio.play()
    } catch (err) {
      setAudioError(err instanceof Error ? err.message : 'Ошибка воспроизведения')
      setPlaying(false)
      stopAudio()
    }
  }

  function openExercise(exercise: ListeningExercise) {
    markUserGesture()
    stopAudio()
    setPlaying(false)
    setCurrent(exercise)
    resetAttemptState(exercise)
  }

  async function generateForTopic(topicId: string) {
    markUserGesture()
    setBusy(true)
    setError(null)
    setAudioError(null)
    try {
      const res = await fetch(`${API_BASE}/listening`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ topic_id: topicId }),
      })
      if (!res.ok) throw new Error(await readError(res))
      const exercise = (await res.json()) as ListeningExercise
      await refreshHistory()
      openExercise(exercise)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Не удалось создать упражнение')
    } finally {
      setBusy(false)
    }
  }

  async function submitAttempt() {
    if (!current || attemptDone || !hasQuiz || !allAnswered) return
    markUserGesture()
    setSubmitting(true)
    setError(null)
    try {
      const res = await fetch(`${API_BASE}/listening/${current.id}/attempt`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          speed_used_slow: speedUsedSlow,
          play_count: playCount,
          answers: selectedAnswers as number[],
        }),
      })
      if (!res.ok) throw new Error(await readError(res))
      const updated = (await res.json()) as ListeningExercise
      setCurrent(updated)
      setTextVisible(true)
      await refreshHistory()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Не удалось сдать ответы')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <main className="app listening">
      <header className="screen-header">
        <h1>听力</h1>
        <p className="tagline">听短文，回答问题，再看文字</p>
        {levelPicker}
      </header>

      {loadingLists ? (
        <p className="muted">Loading…</p>
      ) : (
        <>
          <section className="listening-section" aria-label="Topics">
            <h2 className="section-title">主题</h2>
            <div className="topic-grid">
              {topics.map((topic) => (
                <button
                  key={topic.id}
                  type="button"
                  className="topic-btn"
                  disabled={busy || submitting}
                  onClick={() => void generateForTopic(topic.id)}
                >
                  {topic.title}
                </button>
              ))}
            </div>
          </section>

          {current && (
            <section className="listening-section current-exercise" aria-label="Current exercise">
              <h2 className="section-title">{current.topic_title}</h2>
              <p className="muted exercise-meta">
                {levelLabel(current.level)} · {formatExerciseTime(current.created_at)}
                {current.attempt ? ` · ${current.attempt.score}/10` : ''}
              </p>
              <div className="listening-controls">
                <button
                  type="button"
                  className="listen"
                  disabled={busy || submitting}
                  aria-pressed={playing}
                  onClick={() =>
                    void playExerciseAudio(current.id, playbackRate, {
                      countTowardScore: !current.attempt,
                    })
                  }
                >
                  {playing ? '…' : '听'}
                </button>
                <div className="speed-toggle" role="group" aria-label="Playback speed">
                  <button
                    type="button"
                    className="speed-btn"
                    disabled={busy || submitting || attemptDone}
                    aria-pressed={playbackRate === 1}
                    onClick={() => {
                      markUserGesture()
                      applyPlaybackRate(1)
                    }}
                  >
                    1.0×
                  </button>
                  <button
                    type="button"
                    className="speed-btn"
                    disabled={busy || submitting || attemptDone}
                    aria-pressed={playbackRate === 0.9}
                    onClick={() => {
                      markUserGesture()
                      applyPlaybackRate(0.9)
                    }}
                  >
                    0.9×
                  </button>
                </div>
                <button
                  type="button"
                  className="text-toggle"
                  disabled={busy || submitting || !canRevealText}
                  aria-pressed={textVisible}
                  onClick={() => {
                    markUserGesture()
                    setTextVisible((v) => !v)
                  }}
                >
                  {textVisible ? '隐藏文字' : '显示文字'}
                </button>
              </div>
              {!attemptDone && (
                <p className="muted play-meta">
                  播放 {playCount}
                  {speedUsedSlow ? ' · 曾用 0.9×' : ''}
                </p>
              )}
              {textVisible && canRevealText ? (
                <p className="listening-text">{current.text}</p>
              ) : (
                <p className="muted listening-text-hidden">
                  {canRevealText ? '文字已隐藏' : '答完题后可看文字'}
                </p>
              )}

              {hasQuiz && !quizVisible && !attemptDone && (
                <p className="muted quiz-hint">听完第一遍后回答问题</p>
              )}

              {quizVisible && (
                <div className="listening-quiz" aria-label="Comprehension quiz">
                  <h3 className="section-title">理解题</h3>
                  {current.questions.map((q, qi) => {
                    const selected = selectedAnswers[qi]
                    const correct =
                      typeof q.answer_index === 'number' ? q.answer_index : null
                    return (
                      <fieldset key={`${current.id}-q${qi}`} className="quiz-question">
                        <legend>
                          {qi + 1}. {q.prompt}
                        </legend>
                        <div className="quiz-choices">
                          {q.choices.map((choice, ci) => {
                            let choiceClass = 'quiz-choice'
                            if (attemptDone && correct !== null) {
                              if (ci === correct) choiceClass += ' correct'
                              else if (selected === ci) choiceClass += ' wrong'
                            } else if (selected === ci) {
                              choiceClass += ' selected'
                            }
                            return (
                              <button
                                key={`${qi}-${ci}`}
                                type="button"
                                className={choiceClass}
                                disabled={busy || submitting || attemptDone}
                                aria-pressed={selected === ci}
                                onClick={() => {
                                  markUserGesture()
                                  setSelectedAnswers((prev) => {
                                    const next = [...prev]
                                    next[qi] = ci
                                    return next
                                  })
                                }}
                              >
                                {choice}
                              </button>
                            )
                          })}
                        </div>
                      </fieldset>
                    )
                  })}
                  {!attemptDone ? (
                    <button
                      type="button"
                      className="quiz-submit"
                      disabled={busy || submitting || !allAnswered}
                      onClick={() => void submitAttempt()}
                    >
                      {submitting ? '…' : '提交'}
                    </button>
                  ) : (
                    <p className="quiz-score" role="status">
                      得分：{current.attempt!.score}/10
                      {current.attempt!.wrong_count > 0
                        ? ` · 错 ${current.attempt!.wrong_count}`
                        : ' · 全对'}
                    </p>
                  )}
                </div>
              )}

              {audioError && (
                <p className="error tts-error" role="status">
                  听：{audioError}
                </p>
              )}
            </section>
          )}

          <section className="listening-section" aria-label="History">
            <h2 className="section-title">历史</h2>
            {history.length === 0 ? (
              <p className="muted">还没有听力练习。</p>
            ) : (
              <ul className="history-list">
                {history.map((item) => (
                  <li key={item.id}>
                    <button
                      type="button"
                      className={`history-item${current?.id === item.id ? ' active' : ''}`}
                      disabled={busy || submitting}
                      onClick={() => openExercise(item)}
                    >
                      <span className="history-title">{item.topic_title}</span>
                      <span className="history-meta">
                        {levelLabel(item.level)} · {formatExerciseTime(item.created_at)}
                        {item.attempt ? ` · ${item.attempt.score}/10` : ''}
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </>
      )}

      {busy && <p className="muted">生成中…</p>}
      {error && <p className="error">{error}</p>}
    </main>
  )
}

function App() {
  const [loadingMe, setLoadingMe] = useState(true)
  const [user, setUser] = useState<UserProfile | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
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
  }

  useEffect(() => {
    let cancelled = false
    ;(async () => {
      try {
        const res = await fetch(`${API_BASE}/me`)
        if (!res.ok) throw new Error(await readError(res))
        const data = (await res.json()) as MeResponse
        if (cancelled) return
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
      const data = (await res.json()) as { user: UserProfile; created: boolean }
      setUser(data.user)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Onboarding failed')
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
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update level')
    } finally {
      setBusy(false)
    }
  }

  const currentLevel = (user?.level || 'hsk1').toLowerCase() as HskLevel
  const needsOnboarding = !user?.gender || !user?.voice_id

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

  if (needsOnboarding) {
    return (
      <main className="app">
        <h1>zhongwen-assistant</h1>
        <p className="tagline">Choose a voice for listening exercises.</p>
        <div className="gender-row">
          <button type="button" disabled={busy} onClick={() => chooseGender('female')}>
            Female
          </button>
          <button type="button" disabled={busy} onClick={() => chooseGender('male')}>
            Male
          </button>
        </div>
        {busy && <p className="muted">Saving voice…</p>}
        {error && <p className="error">{error}</p>}
      </main>
    )
  }

  return (
    <ListeningMode
      busy={busy}
      setBusy={setBusy}
      error={error}
      setError={setError}
      markUserGesture={markUserGesture}
      stopAudio={stopAudio}
      audioRef={audioRef}
      objectUrlRef={objectUrlRef}
      levelPicker={<LevelPicker />}
    />
  )
}

export default App
