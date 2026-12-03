import 'dotenv/config';
import express from 'express';
import cors from 'cors';
import { authenticate, requireRole } from './auth.js';

const app = express();
const port = Number(process.env.API_PORT || 4000);
const allowedOrigin = process.env.CORS_ORIGIN || 'http://localhost:5173';

app.use(cors({ origin: allowedOrigin }));
app.use(express.json());

app.get('/health', (_req, res) => res.json({ status: 'ok' }));

app.get('/api/me', authenticate, (req, res) => {
  res.json({ user: req.user });
});

app.get('/api/customer', authenticate, requireRole('CUSTOMER'), (req, res) => {
  res.json({
    title: 'Customer area',
    message: `Welcome ${req.user.username}. You can view your own customer information.`,
    sampleData: { customerNumber: 'CUST-1001', accountStatus: 'Active' }
  });
});

app.get('/api/support', authenticate, requireRole('SUPPORT_AGENT'), (_req, res) => {
  res.json({
    title: 'Support workspace',
    message: 'You can access customer support tools.',
    sampleData: { openCases: 12, queue: 'Customer Care' }
  });
});

app.get('/api/reports', authenticate, requireRole('BUSINESS_MANAGER'), (_req, res) => {
  res.json({
    title: 'Business reports',
    message: 'You can access business performance reports.',
    sampleData: { monthlyActiveCustomers: 8420, serviceUptime: '99.95%' }
  });
});

app.get('/api/admin', authenticate, requireRole('APPLICATION_ADMIN'), (_req, res) => {
  res.json({
    title: 'Application administration',
    message: 'You can access application administration functions.',
    sampleData: { configuredRoles: 4, application: 'Customer Access Portal' }
  });
});

app.listen(port, '0.0.0.0', () => {
  console.log(`Customer Access Portal API listening on ${port}`);
});
