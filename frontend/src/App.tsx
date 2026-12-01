import { Navigate, Route, Routes } from 'react-router-dom'
import { Layout } from './components/Layout'
import { RequireAuth } from './components/RequireAuth'
import { ComingSoon } from './pages/ComingSoon'
import { Login } from './pages/Login'
import { Register } from './pages/Register'

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route path="/register" element={<Register />} />

      {/* Everything below requires a signed-in user. */}
      <Route element={<RequireAuth />}>
        <Route element={<Layout />}>
          <Route index element={<Navigate to="/ask" replace />} />
          <Route
            path="/ask"
            element={
              <ComingSoon
                title="Ask your database"
                module="Modules 6–8"
                what="Type a question, watch each pipeline step run live, then see the SQL, results table, chart and summary."
              />
            }
          />
          <Route
            path="/connections"
            element={<ComingSoon title="Connections" module="Module 3" what="Add, test and remove customer database connections." />}
          />
          <Route
            path="/schema"
            element={<ComingSoon title="Schema" module="Module 4" what="Browse discovered tables, columns and foreign-key relationships." />}
          />
          <Route
            path="/history"
            element={<ComingSoon title="History" module="Module 8" what="Past questions, generated SQL and outcomes, with one-click re-run." />}
          />
          <Route path="*" element={<Navigate to="/ask" replace />} />
        </Route>
      </Route>
    </Routes>
  )
}
