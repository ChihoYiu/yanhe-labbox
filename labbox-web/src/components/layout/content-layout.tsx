import { Outlet, useLocation } from 'react-router-dom';

/** 非工作台页面的滚动容器；首页自行控制全宽 hero。 */
export function ContentLayout() {
  const { pathname } = useLocation();
  const fullBleed = pathname === '/';

  return (
    <main className="h-full overflow-y-auto">
      {fullBleed ? (
        <Outlet />
      ) : (
        <div className="mx-auto w-full max-w-6xl px-4 py-8 sm:px-6 sm:py-10">
          <Outlet />
        </div>
      )}
    </main>
  );
}
