/* eslint-disable react-refresh/only-export-components -- 路由文件导出非组件（标准用法） */
import { Spin } from 'antd'
import { lazy, Suspense, type ReactElement, type ReactNode } from 'react'
import { createBrowserRouter, Navigate } from 'react-router-dom'

import AuthLayout from '@/layouts/AuthLayout'
import MainLayout from '@/layouts/MainLayout'
import { useAuth } from '@/stores/useAuth'

/**
 * 6 路由（/login + 5 业务）全部懒加载 + Suspense。
 * 侧边导航严格对齐原型 5 项（首页/上传识别/数据概览/识别历史/系统设置）。
 * 阶段 3：设置页对游客隐藏入口并拦截直接访问（游客重定向 /login）。
 */

const Login = lazy(() => import('@/pages/Login'))
const Home = lazy(() => import('@/pages/Home'))
const Upload = lazy(() => import('@/pages/Upload'))
const Stats = lazy(() => import('@/pages/Stats'))
const Records = lazy(() => import('@/pages/Records'))
const Settings = lazy(() => import('@/pages/Settings'))

function Lazy({ children }: { children: ReactNode }) {
  return (
    <Suspense
      fallback={
        <div className="page-placeholder">
          <Spin size="large" />
        </div>
      }
    >
      {children}
    </Suspense>
  )
}

/** 游客守卫：设置页游客隐藏入口并拦截直接访问（系统设置 PRD BR-01/AC-08） */
function RequireUser({ children }: { children: ReactElement }) {
  const isGuest = useAuth((s) => s.isGuest)
  if (isGuest) {
    return <Navigate to="/login" replace />
  }
  return children
}

/** 首屏守卫：未选择身份（首次访问）→ /login；游客（已选游客浏览）或登录用户放行 */
function RequireEntry({ children }: { children: ReactElement }) {
  const user = useAuth((s) => s.user)
  if (user == null) {
    return <Navigate to="/login" replace />
  }
  return children
}

export const router = createBrowserRouter([
  {
    path: '/login',
    element: <AuthLayout />,
    children: [
      {
        index: true,
        element: (
          <Lazy>
            <Login />
          </Lazy>
        ),
      },
    ],
  },
  {
    path: '/',
    element: (
      <RequireEntry>
        <MainLayout />
      </RequireEntry>
    ),
    children: [
      {
        index: true,
        element: (
          <Lazy>
            <Home />
          </Lazy>
        ),
      },
      {
        path: 'upload',
        element: (
          <Lazy>
            <Upload />
          </Lazy>
        ),
      },
      {
        path: 'stats',
        element: (
          <Lazy>
            <Stats />
          </Lazy>
        ),
      },
      {
        path: 'records',
        element: (
          <Lazy>
            <Records />
          </Lazy>
        ),
      },
      {
        path: 'settings',
        element: (
          <RequireUser>
            <Lazy>
              <Settings />
            </Lazy>
          </RequireUser>
        ),
      },
      { path: '*', element: <Navigate to="/" replace /> },
    ],
  },
])
