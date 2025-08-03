import React, { useState, useEffect } from 'react';
import * as Tabs from '@radix-ui/react-tabs';
import { CheckCircledIcon, CrossCircledIcon, ReloadIcon } from '@radix-ui/react-icons';
import axios from 'axios';
import Phase1Tab from '../components/Phase1Tab';
import Phase2Tab from '../components/Phase2Tab';

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8100';

interface ServiceStatus {
  [key: string]: boolean;
}

interface HealthResponse {
  status: string;
  services: ServiceStatus;
  timestamp: string;
}

interface LogEntry {
  timestamp: string;
  level: string;
  message: string;
  run_id: string;
}

export default function Home() {
  const [activeTab, setActiveTab] = useState('0');
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [logs, setLogs] = useState<LogEntry[]>([]);
  const [isRunning, setIsRunning] = useState(false);
  const [currentRunId, setCurrentRunId] = useState<string | null>(null);
  const [socket, setSocket] = useState<any>(null);

  // Fetch health status
  const fetchHealth = async () => {
    try {
      const response = await axios.get(`${API_URL}/health`);
      setHealth(response.data);
    } catch (error) {
      console.error('Failed to fetch health:', error);
    }
  };

  // Run self-test
  const runSelfTest = async () => {
    try {
      setIsRunning(true);
      setLogs([]);
      
      const response = await axios.post(`${API_URL}/runs/0`);
      const { run_id } = response.data;
      setCurrentRunId(run_id);
      
      // Connect to WebSocket for logs
      connectToLogs(run_id);
    } catch (error) {
      console.error('Failed to start self-test:', error);
      setIsRunning(false);
    }
  };

  // Connect to WebSocket for log streaming
  const connectToLogs = (runId: string) => {
    const ws = new WebSocket(`ws://localhost:8100/runs/${runId}/logs`);
    
    ws.onmessage = (event) => {
      const logEntry = JSON.parse(event.data);
      setLogs(prev => [...prev, logEntry]);
      
      // Check if test is done
      if (logEntry.message === 'DONE' || logEntry.level === 'ERROR') {
        setIsRunning(false);
      }
    };
    
    ws.onerror = (error) => {
      console.error('WebSocket error:', error);
      setIsRunning(false);
    };
    
    ws.onclose = () => {
      setIsRunning(false);
    };
    
    setSocket(ws);
  };

  // Initial health check
  useEffect(() => {
    fetchHealth();
    const interval = setInterval(fetchHealth, 5000); // Check every 5 seconds
    
    return () => {
      clearInterval(interval);
      if (socket) socket.close();
    };
  }, []);

  const ServiceChip = ({ name, status }: { name: string; status: boolean }) => (
    <div className={`flex items-center gap-2 px-3 py-1 rounded-full text-sm ${
      status ? 'bg-green-100 text-green-800' : 'bg-red-100 text-red-800'
    }`}>
      {status ? <CheckCircledIcon /> : <CrossCircledIcon />}
      <span className="capitalize">{name}</span>
    </div>
  );

  const LogLine = ({ log }: { log: LogEntry }) => {
    const levelColors: { [key: string]: string } = {
      INFO: 'text-blue-600',
      SUCCESS: 'text-green-600',
      ERROR: 'text-red-600',
      WARNING: 'text-yellow-600',
    };

    return (
      <div className="font-mono text-sm py-1">
        <span className="text-gray-500">{new Date(log.timestamp).toLocaleTimeString()}</span>
        {' '}
        <span className={levelColors[log.level] || 'text-gray-600'}>[{log.level}]</span>
        {' '}
        <span>{log.message}</span>
      </div>
    );
  };

  return (
    <div className="min-h-screen bg-gray-50">
      <div className="container mx-auto p-8">
        <h1 className="text-3xl font-bold mb-8">Engine3 Extraction Platform</h1>
        
        <Tabs.Root value={activeTab} onValueChange={setActiveTab}>
          <Tabs.List className="flex gap-4 border-b mb-8">
            <Tabs.Trigger 
              value="0" 
              className={`pb-2 px-1 font-medium transition-colors border-b-2 ${
                activeTab === '0' ? 'border-blue-500 text-blue-600' : 'border-transparent'
              }`}
            >
              0 Setup
            </Tabs.Trigger>
            <Tabs.Trigger 
              value="1" 
              className={`pb-2 px-1 font-medium transition-colors border-b-2 ${
                activeTab === '1' ? 'border-blue-500 text-blue-600' : 'border-transparent'
              }`}
            >
              1 Discover
            </Tabs.Trigger>
            <Tabs.Trigger 
              value="2" 
              className={`pb-2 px-1 font-medium transition-colors border-b-2 ${
                activeTab === '2' ? 'border-blue-500 text-blue-600' : 'border-transparent'
              }`}
            >
              2 Crawl
            </Tabs.Trigger>
            <Tabs.Trigger 
              value="3" 
              className={`pb-2 px-1 font-medium transition-colors border-b-2 ${
                activeTab === '3' ? 'border-blue-500 text-blue-600' : 'border-transparent'
              }`}
            >
              3 Extract
            </Tabs.Trigger>
          </Tabs.List>
          
          <Tabs.Content value="0" className="space-y-6">
            {/* Service Status */}
            <div className="bg-white p-6 rounded-lg shadow">
              <h2 className="text-xl font-semibold mb-4">Service Status</h2>
              <div className="flex gap-4 flex-wrap">
                {health && Object.entries(health.services).map(([name, status]) => (
                  <ServiceChip key={name} name={name} status={status} />
                ))}
              </div>
              <button
                onClick={fetchHealth}
                className="mt-4 text-sm text-blue-600 hover:text-blue-800"
              >
                <ReloadIcon className="inline mr-1" /> Refresh
              </button>
            </div>

            {/* Self Test */}
            <div className="bg-white p-6 rounded-lg shadow">
              <h2 className="text-xl font-semibold mb-4">Self Test</h2>
              <p className="text-gray-600 mb-4">
                Run a self-test to verify the system is working correctly.
              </p>
              <button
                onClick={runSelfTest}
                disabled={isRunning}
                className={`px-4 py-2 rounded font-medium transition-colors ${
                  isRunning 
                    ? 'bg-gray-300 text-gray-500 cursor-not-allowed' 
                    : 'bg-blue-500 text-white hover:bg-blue-600'
                }`}
              >
                {isRunning ? 'Running...' : 'Run Self Test'}
              </button>
            </div>

            {/* Live Logs */}
            <div className="bg-white p-6 rounded-lg shadow">
              <h2 className="text-xl font-semibold mb-4">Live Logs</h2>
              <div className="bg-gray-900 text-gray-100 p-4 rounded h-64 overflow-y-auto">
                {logs.length === 0 ? (
                  <div className="text-gray-500">No logs yet. Run a self-test to see logs.</div>
                ) : (
                  logs.map((log, index) => <LogLine key={index} log={log} />)
                )}
              </div>
            </div>

            {/* Config Editor Placeholder */}
            <div className="bg-white p-6 rounded-lg shadow">
              <h2 className="text-xl font-semibold mb-4">Configuration</h2>
              <p className="text-gray-600">
                Configuration editors will be available here for managing YAML/JSON configs.
              </p>
            </div>
          </Tabs.Content>
          
          <Tabs.Content value="1">
            <Phase1Tab />
          </Tabs.Content>
          
          <Tabs.Content value="2">
            <Phase2Tab />
          </Tabs.Content>
          
          <Tabs.Content value="3">
            <div className="bg-white p-6 rounded-lg shadow">
              <h2 className="text-xl font-semibold mb-4">Phase 3: Universal Extraction</h2>
              <p className="text-gray-600">
                This phase will extract structured data using LLMs with custom schemas and tagging.
              </p>
              <p className="text-sm text-gray-500 mt-2">Coming in Phase 3 implementation...</p>
            </div>
          </Tabs.Content>
        </Tabs.Root>
      </div>
    </div>
  );
}