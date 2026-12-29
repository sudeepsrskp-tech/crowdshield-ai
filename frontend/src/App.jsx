import { Routes, Route } from 'react-router-dom'
import Navbar from './components/Navbar'
import Footer from './components/Footer'
import { ProtectedRoute, AdminRoute } from './components/RouteGuards'
import { ToastProvider } from './components/ui'

import Home from './pages/Home'
import Login from './pages/Login'
import Register from './pages/Register'
import Campaigns from './pages/Campaigns'
import CampaignDetail from './pages/CampaignDetail'
import CreateCampaign from './pages/CreateCampaign'
import Dashboard from './pages/Dashboard'
import AdminPanel from './pages/AdminPanel'
import AdminInvestigations from './pages/AdminInvestigations'

export default function App() {
  return (
    <ToastProvider>
      <div className="app-shell">
        <Navbar />
        <main className="app-main">
          <Routes>
            <Route path="/" element={<Home />} />
            <Route path="/login" element={<Login />} />
            <Route path="/register" element={<Register />} />
            <Route path="/campaigns" element={<Campaigns />} />
            <Route path="/campaigns/:id" element={<CampaignDetail />} />
            <Route path="/create-campaign" element={
              <ProtectedRoute><CreateCampaign /></ProtectedRoute>
            } />
            <Route path="/dashboard" element={
              <ProtectedRoute><Dashboard /></ProtectedRoute>
            } />
            <Route path="/admin" element={
              <AdminRoute><AdminPanel /></AdminRoute>
            } />
            <Route path="/admin/investigations" element={
              <AdminRoute><AdminInvestigations /></AdminRoute>
            } />
            <Route path="*" element={<NotFound />} />
          </Routes>
        </main>
        <Footer />
      </div>
    </ToastProvider>
  )
}

function NotFound() {
  return (
    <div className="container page-pad text-center">
      <h2>Page not found</h2>
      <p className="text-dim">The page you're looking for doesn't exist.</p>
    </div>
  )
}
