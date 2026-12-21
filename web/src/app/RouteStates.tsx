import { Link, isRouteErrorResponse, useRouteError } from 'react-router';
import { ErrorState, Skeleton } from '../design/primitives';
import { useTitle } from './useTitle';

export function NotFound() {
  useTitle('Not found');
  return (
    <div className="wrap view-head">
      <h1 className="t-h2">
        Not in <em>this commentary.</em>
      </h1>
      <ErrorState kind="empty" title="No view at this address" message={<Link to="/">Back to the story</Link>} />
    </div>
  );
}

export function RouteError() {
  const err = useRouteError();
  const status = isRouteErrorResponse(err) ? `HTTP ${err.status}` : undefined;
  return (
    <div className="wrap view-head">
      <h1 className="t-h2">This view did not load</h1>
      <ErrorState title="Something went wrong while opening this view" code={status} onRetry={() => window.location.reload()} />
    </div>
  );
}

export function RouteLoading() {
  return (
    <div className="wrap route-loading">
      <Skeleton lines={4} label="Loading the view" />
    </div>
  );
}
