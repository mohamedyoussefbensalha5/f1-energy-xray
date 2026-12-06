import { Suspense, lazy } from 'react'
import { Route, Routes } from 'react-router-dom'
import Layout from './components/Layout'
import { Loading } from './components/ui'
import Dashboard from './pages/Dashboard'

// Chart-heavy pages are loaded on demand to keep the first load small.
const AnalysisPage = lazy(() => import('./pages/AnalysisPage'))
const AssumptionsPage = lazy(() => import('./pages/AssumptionsPage'))
const MethodPage = lazy(() => import('./pages/MethodPage'))
const ValidationPage = lazy(() => import('./pages/ValidationPage'))

export default function AppRoutes() {
  return (
    <Suspense fallback={<Loading />}>
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<Dashboard />} />
        <Route path="analyses/:id" element={<AnalysisPage />} />
        <Route path="validation" element={<ValidationPage />} />
        <Route path="assumptions" element={<AssumptionsPage />} />
        <Route path="method" element={<MethodPage />} />
        <Route path="*" element={<p className="text-muted">Page not found.</p>} />
      </Route>
    </Routes>
    </Suspense>
  )
}
