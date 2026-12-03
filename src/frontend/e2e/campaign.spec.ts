// System tests: the browser drives the whole application started with Docker Compose (frontend → nginx →
// coordinator → agents-service and harness-service → PostgreSQL, MongoDB, k6). Start it with scripts/start_local.sh.
import { expect, test, type Page } from '@playwright/test';

const SIGNED_IN = JSON.stringify({ email: 'dev@atlas.local', role: 'user' });
const signedIn = (page: Page) => page.addInitScript(session => localStorage.setItem('atlas-session', session), SIGNED_IN);
const MINUTE = 60_000;

test('a user signs in, runs a capacity test on QuickPizza and reads the results', async ({ page }, testInfo) => {
  const shot = async (name: string) => testInfo.attach(name, { body: await page.screenshot({ fullPage: true }), contentType: 'image/png' });

  await test.step('sign in', async () => {
    await page.goto('/');
    await page.getByRole('button', { name: 'Continue', exact: true }).click(); // development sign-in as dev@atlas.local
    await expect(page.getByRole('heading', { name: 'Services' })).toBeVisible();
  });

  let campaignId = '';

  await test.step('describe the test: the pre-approved QuickPizza image, SLOs from a description, GET / preset', async () => {
    await page.getByRole('button', { name: 'New Test' }).first().click();
    await page.getByRole('button', { name: /quickpizza/i }).first().click();
    await page.getByRole('button', { name: 'Continue →' }).click();
    await page.getByPlaceholder(/QuickPizza serves pizza recommendations/).fill('Find the capacity of quickpizza with p95 under 300 ms and errors under 1%');
    await page.getByRole('button', { name: 'Fill from description →' }).click();
    // The request-understanding agent filled the SLOs; the QuickPizza preset sets the request to load.
    await page.getByRole('button', { name: 'Home page · GET /' }).click();
    const field = (label: string) => page.locator('div', { has: page.getByText(label, { exact: true }) }).last().locator('input');
    await expect(field('p95 target (ms)')).toHaveValue('300');
    await expect(field('Path')).toHaveValue('/');
    await shot('1-new-test');
    await page.getByRole('button', { name: 'Validate reviewed targets →' }).click();
  });

  await test.step('the agents understand and validate the request; the user approves the plan', async () => {
    await expect(page.getByRole('button', { name: 'Review →' })).toBeEnabled({ timeout: 3 * MINUTE });
    await page.getByRole('button', { name: 'Review →' }).click();
    await shot('2-plan');
    await page.getByRole('button', { name: 'Run Test with This Plan' }).click();
    await expect(page).toHaveURL(/#\/campaigns\/[^/]+\/live$/);
    campaignId = new URL(page.url()).hash.split('/')[2];
  });

  await test.step('the campaign runs to the end in Live Run', async () => {
    // Live Run's own content (the toast after approval disappears after about 3 s).
    await expect(page.getByRole('button', { name: /Results so far →|View Results →/ })).toBeVisible();
    await shot('3-live-run');
    await expect(page.getByRole('button', { name: 'View Results →' })).toBeVisible({ timeout: 8 * MINUTE });
  });

  await test.step('the results show the capacity estimate and the report tabs', async () => {
    await page.getByRole('button', { name: 'View Results →' }).click();
    await expect(page.getByText(/Capacity ≈ [\d.,]+ req\/s|At least [\d.,]+ req\/s/).first()).toBeVisible();
    await shot('4-results');
    await page.getByRole('button', { name: 'Metrics' }).click();
    await expect(page.getByRole('table').first()).toBeVisible();
  });

  await test.step('the run appears in History', async () => {
    await page.goto('/#/history');
    await expect(page.getByRole('heading', { name: 'History' })).toBeVisible();
    // Newest run first: its View button opens this campaign.
    await page.getByRole('button', { name: 'View', exact: true }).first().click();
    await expect(page).toHaveURL(new RegExp(`#/campaigns/${campaignId}$`));
  });
});

test.describe('error, empty and offline states', () => {
  test.beforeEach(({ page }) => signedIn(page));

  test('the coordinator is unreachable: offline banner instead of empty data', async ({ page }) => {
    // API paths only: under `npm run dev`, module URLs such as /src/api/client.ts must still load.
    await page.route(url => url.pathname.startsWith('/api/') || url.pathname === '/readyz', route => route.abort('connectionrefused'));
    await page.goto('/');
    await expect(page.getByText(/Coordinator offline/)).toBeVisible();
    await expect(page.getByText('Campaigns: The coordinator is not reachable.')).toBeVisible();
  });

  test('the campaign list fails: the error is shown', async ({ page }) => {
    await page.route(/\/api\/v1\/campaigns\?/, route =>
      route.fulfill({ status: 500, json: { error: { code: 'INTERNAL', message: 'database unavailable' } } }));
    await page.goto('/');
    await expect(page.getByText('Campaigns: INTERNAL: database unavailable')).toBeVisible();
  });

  test('no campaign and no target yet: the empty state offers a new test', async ({ page }) => {
    await page.route(/\/api\/v1\/(campaigns\?|targets$)/, route => route.fulfill({ json: { items: [], next_cursor: null } }));
    await page.goto('/');
    await expect(page.getByText('No services tested yet')).toBeVisible();
    await page.getByRole('button', { name: 'New Test' }).last().click();
    await expect(page.getByRole('heading', { name: 'New Test' })).toBeVisible();
  });

  test('a campaign that does not exist', async ({ page }) => {
    await page.goto('/#/campaigns/does-not-exist');
    await expect(page.getByText(/NOT_FOUND|not available/).first()).toBeVisible();
  });
});
