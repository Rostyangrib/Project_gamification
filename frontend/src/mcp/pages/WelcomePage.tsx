import { Link } from 'react-router-dom'
import { useAuth } from '../context/AuthContext'

export default function WelcomePage() {
  const { user } = useAuth()

  if (!user) return null

  return (
    <div className="min-h-screen flex items-center justify-center bg-blue-50 px-4 py-8">
      <div className="w-full max-w-lg">
        <div className="bg-white border border-blue-200 rounded-lg p-8 shadow-sm text-center">
          <h1 className="platform-page-title text-blue-900 mb-1">
            Добро пожаловать, {user.name}!
          </h1>

          <div className="grid grid-cols-2 gap-3 text-left mb-8">
            {[
              ['Роль', user.role],
              ['Отдел', user.department],
              ['Допуск', String(user.clearance_level)],
              ['Локация', user.location],
            ].map(([label, value]) => (
              <div key={label} className="bg-blue-50 border border-blue-100 rounded-md px-3 py-2">
                <p className="text-blue-500 text-xs">{label}</p>
                <p className="text-blue-900 text-sm font-medium">{value}</p>
              </div>
            ))}
          </div>

          <Link
            to="/"
            className="inline-block px-6 py-2.5 rounded-md border border-blue-300 bg-white hover:bg-blue-50 text-blue-700 font-medium transition"
          >
            На платформу
          </Link>
        </div>
      </div>
    </div>
  )
}
