import { test } from '@e2e-dev/web';
import { credentials, expect } from 'e2e';

test('a User logs in with email and password', async ({ app, browser, screen }) => {
  const tester = credentials.user('tester');

  await app.open('/login');
  await screen.getByLabel('Email').fill(tester.username);
  await screen.getByLabel('Password').fill(tester.password);
  await screen.getByRole('button', 'Log in').tap();

  await expect(browser).toHaveURL('/brands');
  await expect(screen.getByRole('heading', 'Brands')).toBeVisible();
});
