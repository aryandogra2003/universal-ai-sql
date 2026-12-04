import { Navigate, Route, Routes } from 'react-router-dom'
import { Layout } from './components/Layout'
import { RequireAuth } from './components/RequireAuth'
import { Ask } from './pages/Ask'
import { Audit } from './pages/Audit'
import { Connections } from './pages/Connections'
import { History } from './pages/History'
import { Login } from './pages/Login'
import { Register } from './pages/Register'
import { SchemaBrowser } from './pages/SchemaBrowser'
import { WorkspaceProvider } from './workspace/WorkspaceContext'

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route path="/register" element={<Register />} />

      {/* Everything below requires a signed-in user. */}
      <Route element={<RequireAuth />}>
        <Route
          element={
            <WorkspaceProvider>
              <Layout />
            </WorkspaceProvider>
          }
        >
          <Route index element={<Navigate to="/ask" replace />} />
          <Route path="/ask" element={<Ask />} />
          <Route path="/connections" element={<Connections />} />
          <Route path="/schema" element={<SchemaBrowser />} />
          <Route path="/history" element={<History />} />
          <Route path="/audit" element={<Audit />} />
          <Route path="*" element={<Navigate to="/ask" replace />} />
        </Route>
      </Route>
    </Routes>
  )
}
