import { lazy, Suspense } from 'react'
import { BrowserRouter, Route, Routes } from 'react-router-dom'
import Layout from './Layout'
import { RoleProvider } from './role'
import { PaletteProvider } from './CommandPalette'

// Each page loads on first visit, so the landing page doesn't download the reviewer app and vice versa.
const Landing = lazy(() => import('./pages/Landing'))
const Dashboard = lazy(() => import('./pages/Dashboard'))
const Insights = lazy(() => import('./pages/Insights'))
const NewRun = lazy(() => import('./pages/NewRun'))
const CaseView = lazy(() => import('./pages/CaseView'))
const ReviewQueue = lazy(() => import('./pages/ReviewQueue'))
const VendorMaster = lazy(() => import('./pages/VendorMaster'))
const Accuracy = lazy(() => import('./pages/Accuracy'))
const CaseMemo = lazy(() => import('./pages/CaseMemo'))
const Apply = lazy(() => import('./pages/Apply'))
const VendorPortal = lazy(() => import('./pages/VendorPortal'))
const FixPage = lazy(() => import('./pages/FixPage'))

export default function App() {
  return (
    <RoleProvider>
      <BrowserRouter>
        <PaletteProvider>
          <Suspense fallback={<div className="min-h-screen" />}>
            <Routes>
              <Route path="/" element={<Landing />} />
              <Route path="/fix/:token" element={<FixPage />} />
              <Route path="/portal" element={<VendorPortal />} />
              <Route path="/cases/:id/memo" element={<CaseMemo />} />
              <Route path="/apply" element={<Apply />} />
              <Route element={<Layout />}>
                <Route path="/overview" element={<Dashboard />} />
                <Route path="/insights" element={<Insights />} />
                <Route path="/new" element={<NewRun />} />
                <Route path="/cases/:id" element={<CaseView />} />
                <Route path="/review" element={<ReviewQueue />} />
                <Route path="/vendors" element={<VendorMaster />} />
                <Route path="/accuracy" element={<Accuracy />} />
              </Route>
            </Routes>
          </Suspense>
        </PaletteProvider>
      </BrowserRouter>
    </RoleProvider>
  )
}
