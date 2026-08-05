import { useCallback, useEffect, useState } from 'react'
import AuthPage from './pages/AuthPage'
import ConversationPage from './pages/ConversationPage'
import Brand from './components/Brand'
import ThemeToggle from './components/ThemeToggle'

const API_URL = import.meta.env.VITE_API_URL ?? 'http://localhost:8000'
const TOKEN_KEY = 'kokotalk_token'

interface Scenario {
  id: string
  title: string
  cefr_target: string
}

interface Material {
  id: string
  filename: string
  file_type: string
  created_at: string
}

const SCENARIO_META: Record<string, { icon: string; desc: string; level: string }> = {
  job_interview: {
    icon: '💼',
    desc: 'Practica una entrevista laboral en inglés con un reclutador.',
    level: 'B1+',
  },
  restaurant: {
    icon: '🍽️',
    desc: 'Pide comida, pregunta por el menú y paga la cuenta.',
    level: 'A2+',
  },
  free_chat: {
    icon: '💬',
    desc: 'Charla libre sin guion, adaptada a tu nivel.',
    level: 'Todos',
  },
}

export default function App() {
  const [token, setToken] = useState<string | null>(
    () => localStorage.getItem(TOKEN_KEY),
  )
  const [scenarios, setScenarios] = useState<Scenario[]>([])
  const [activeScenario, setActiveScenario] = useState<string | null>(null)
  
  const [materials, setMaterials] = useState<Material[]>([])
  const [uploading, setUploading] = useState(false)
  const [uploadError, setUploadError] = useState<string | null>(null)

  useEffect(() => {
    if (!token) return
    fetch(`${API_URL}/scenarios`)
      .then((r) => r.json())
      .then((data) => setScenarios(data))
      .catch(() => setScenarios([]))
  }, [token])

  const fetchMaterials = useCallback(() => {
    if (!token) return
    fetch(`${API_URL}/users/me/materials`, {
      headers: {
        Authorization: `Bearer ${token}`,
      },
    })
      .then((r) => {
        if (!r.ok) throw new Error('Error al cargar materiales')
        return r.json()
      })
      .then((data) => setMaterials(data))
      .catch((err) => console.error(err))
  }, [token])

  useEffect(() => {
    if (token) {
      fetchMaterials()
    }
  }, [token, fetchMaterials])

  const handleUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (!file || !token) return

    const ext = file.name.split('.').pop()?.toLowerCase()
    if (ext !== 'pdf' && ext !== 'pptx') {
      setUploadError('Solo se permiten archivos .pdf o .pptx')
      return
    }

    if (file.size > 20 * 1024 * 1024) {
      setUploadError('El archivo excede el tamaño máximo de 20 MB')
      return
    }

    setUploading(true)
    setUploadError(null)

    const formData = new FormData()
    formData.append('file', file)

    try {
      const resp = await fetch(`${API_URL}/users/me/materials`, {
        method: 'POST',
        headers: {
          Authorization: `Bearer ${token}`,
        },
        body: formData,
      })

      if (resp.status === 409) {
        throw new Error('Ya subiste este archivo anteriormente')
      }
      if (!resp.ok) {
        const detail = await resp.json().then((d) => d.detail).catch(() => 'Error al subir archivo')
        throw new Error(detail)
      }

      await resp.json()
      fetchMaterials()
    } catch (err: any) {
      setUploadError(err.message || 'Error al subir el archivo')
    } finally {
      setUploading(false)
      e.target.value = ''
    }
  }

  const handleDeleteMaterial = async (id: string) => {
    if (!token) return
    try {
      const resp = await fetch(`${API_URL}/users/me/materials/${id}`, {
        method: 'DELETE',
        headers: {
          Authorization: `Bearer ${token}`,
        },
      })
      if (!resp.ok) throw new Error('Error al eliminar material')
      fetchMaterials()
    } catch (err: any) {
      console.error(err)
    }
  }

  const onAuthenticated = (newToken: string) => {
    localStorage.setItem(TOKEN_KEY, newToken)
    setToken(newToken)
  }

  const onLogout = () => {
    localStorage.removeItem(TOKEN_KEY)
    setToken(null)
  }

  if (!token) {
    return <AuthPage onAuthenticated={onAuthenticated} />
  }

  if (activeScenario) {
    return (
      <ConversationPage
        scenarioId={activeScenario}
        token={token}
        activeMaterialsCount={materials.length}
        onExit={() => setActiveScenario(null)}
      />
    )
  }

  return (
    <div className="home">
      <header className="home__header">
        <Brand />
        <div className="home__actions">
          <ThemeToggle />
          <button className="home__logout" onClick={onLogout}>
            Cerrar sesión
          </button>
        </div>
      </header>

      <div className="home__layout">
        <main className="home__main">
          <div className="home__intro">
            <span className="home__eyebrow">Práctica de inglés hablado</span>
            <h2>¿Qué quieres practicar hoy?</h2>
            <p>Elige un escenario y habla con tu tutor de inglés en tiempo real.</p>
          </div>

          <div className="scenario-list">
            {scenarios.map((s) => {
              const meta = SCENARIO_META[s.id] ?? {
                icon: '🎯',
                desc: `Nivel objetivo: ${s.cefr_target}`,
                level: s.cefr_target,
              }
              return (
                <button
                  key={s.id}
                  className="scenario-card"
                  onClick={() => setActiveScenario(s.id)}
                >
                  <span className="scenario-card__icon" aria-hidden="true">
                    {meta.icon}
                  </span>
                  <h3 className="scenario-card__title">{s.title}</h3>
                  <p className="scenario-card__desc">{meta.desc}</p>
                  <span className="scenario-card__meta">Nivel: {meta.level}</span>
                </button>
              )
            })}
          </div>
        </main>

        <aside className="home__sidebar">
          <div className="materials-panel">
            <h3 className="materials-panel__title">📚 Mis Materiales RAG</h3>
            <p className="materials-panel__subtitle">
              Sube tus archivos PDF o PPTX (clases, lecturas, vocabulario) para alimentar la base de conocimiento del tutor.
            </p>

            <div className="materials-panel__upload-box">
              <label className="upload-btn">
                <span>{uploading ? 'Subiendo...' : 'Subir Archivo (.pdf, .pptx)'}</span>
                <input
                  type="file"
                  accept=".pdf,.pptx"
                  onChange={handleUpload}
                  disabled={uploading}
                  style={{ display: 'none' }}
                />
              </label>
              <span className="upload-hint">Máx. 20 MB</span>
            </div>

            {uploadError && <div className="materials-panel__error">{uploadError}</div>}

            <div className="materials-list">
              {materials.length === 0 ? (
                <p className="materials-list__empty">No has subido materiales aún. El tutor usará el contexto general del escenario.</p>
              ) : (
                materials.map((m) => (
                  <div key={m.id} className="material-item">
                    <span className="material-item__icon">
                      {m.file_type === 'pdf' ? '📄' : '📊'}
                    </span>
                    <span className="material-item__name" title={m.filename}>
                      {m.filename}
                    </span>
                    <button
                      className="material-item__delete"
                      onClick={() => handleDeleteMaterial(m.id)}
                      aria-label="Eliminar"
                    >
                      🗑️
                    </button>
                  </div>
                ))
              )}
            </div>
          </div>
        </aside>
      </div>
    </div>
  )
}
