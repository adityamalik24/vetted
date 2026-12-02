import { BrowserRouter, Route, Routes } from 'react-router-dom'
import Layout from './Layout'
import CaseView from './pages/CaseView'
import Dashboard from './pages/Dashboard'
import FixPage from './pages/FixPage'
import Insights from './pages/Insights'
import VendorPortal from './pages/VendorPortal'
import { RoleProvider } from './role'
import { PaletteProvider } from './CommandPalette'
import Landing from './pages/Landing'
import NewRun from './pages/NewRun'
import ReviewQueue from './pages/ReviewQueue'
import VendorMaster from './pages/VendorMaster'

export default function App() {
  return (
    <RoleProvider>
    <BrowserRouter>
      <PaletteProvider>
      <Routes>
        <Route path="/" element={<Landing />} />
        <Route path="/fix/:token" element={<FixPage />} />
        <Route path="/portal" element={<VendorPortal />} />
        <Route element={<Layout />}>
          <Route path="/overview" element={<Dashboard />} />
          <Route path="/insights" element={<Insights />} />
          <Route path="/new" element={<NewRun />} />
          <Route path="/cases/:id" element={<CaseView />} />
          <Route path="/review" element={<ReviewQueue />} />
          <Route path="/vendors" element={<VendorMaster />} />
        </Route>
      </Routes>
      </PaletteProvider>
    </BrowserRouter>
    </RoleProvider>
  )
}
