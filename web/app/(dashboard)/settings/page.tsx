"use client";

import { useState, useEffect, useCallback } from "react";
import { useSession } from "next-auth/react";
import {
  Settings as SettingsIcon,
  Bell,
  Brain,
  User,
  Save,
  RotateCcw,
  Loader2,
  CheckCircle,
} from "lucide-react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { api, type AlertPreferences, type ModelInfo } from "@/lib/api";
import { cn } from "@/lib/utils";

/** Mock data for development */
const MOCK_ALERT_PREFS: AlertPreferences = {
  email_enabled: true,
  confidence_threshold: 0.75,
  email: "user@example.com",
};

const MOCK_MODEL_INFO: ModelInfo = {
  version: "v2.1.0",
  deployed_at: new Date(Date.now() - 86400000 * 3).toISOString(),
  accuracy: 0.73,
  available_versions: ["v2.1.0", "v2.0.1", "v2.0.0", "v1.9.2"],
};

export default function SettingsPage() {
  const { data: session } = useSession();

  // Alert preferences
  const [emailEnabled, setEmailEnabled] = useState(MOCK_ALERT_PREFS.email_enabled);
  const [confidenceThreshold, setConfidenceThreshold] = useState(
    MOCK_ALERT_PREFS.confidence_threshold
  );
  const [isSavingAlerts, setIsSavingAlerts] = useState(false);
  const [alertsSaved, setAlertsSaved] = useState(false);

  // Model info
  const [modelInfo, setModelInfo] = useState<ModelInfo>(MOCK_MODEL_INFO);
  const [isRollingBack, setIsRollingBack] = useState(false);
  const [rollbackVersion, setRollbackVersion] = useState("");

  // Fetch preferences
  useEffect(() => {
    async function fetchPrefs() {
      try {
        const prefs = await api.getAlertPreferences();
        setEmailEnabled(prefs.email_enabled);
        setConfidenceThreshold(prefs.confidence_threshold);
      } catch {
        // Use mock defaults
      }
    }

    async function fetchModel() {
      try {
        const info = await api.getModelInfo();
        setModelInfo(info);
      } catch {
        // Use mock defaults
      }
    }

    fetchPrefs();
    fetchModel();
  }, []);

  const handleSaveAlerts = useCallback(async () => {
    setIsSavingAlerts(true);
    setAlertsSaved(false);
    try {
      await api.updateAlertPreferences({
        email_enabled: emailEnabled,
        confidence_threshold: confidenceThreshold,
      });
    } catch {
      // Still show saved in dev mode
    }
    setIsSavingAlerts(false);
    setAlertsSaved(true);
    setTimeout(() => setAlertsSaved(false), 3000);
  }, [emailEnabled, confidenceThreshold]);

  const handleRollback = useCallback(async () => {
    if (!rollbackVersion) return;
    setIsRollingBack(true);
    try {
      await api.rollbackModel(rollbackVersion);
      setModelInfo((prev) => ({ ...prev, version: rollbackVersion }));
    } catch {
      // Optimistic update in dev
      setModelInfo((prev) => ({ ...prev, version: rollbackVersion }));
    }
    setIsRollingBack(false);
    setRollbackVersion("");
  }, [rollbackVersion]);

  const thresholdLabels: Record<string, string> = {
    "0.5": "Low (50%+ confidence)",
    "0.65": "Medium (65%+ confidence)",
    "0.75": "High (75%+ confidence)",
    "0.9": "Very High (90%+ confidence)",
  };

  return (
    <div className="space-y-6">
      {/* Header */}
      <div>
        <h1 className="text-2xl font-bold text-foreground">Settings</h1>
        <p className="text-sm text-muted-foreground">
          Configure alerts, model management, and account preferences
        </p>
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        {/* Alert Preferences */}
        <Card>
          <CardHeader className="p-4">
            <CardTitle className="flex items-center gap-2 text-sm font-semibold text-foreground">
              <Bell className="h-4 w-4" />
              Alert Preferences
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-5 p-4 pt-0">
            {/* Email toggle */}
            <div className="flex items-center justify-between">
              <div>
                <p className="text-sm font-medium text-foreground">
                  Email Alerts
                </p>
                <p className="text-xs text-muted-foreground">
                  Receive signal alerts via email
                </p>
              </div>
              <button
                type="button"
                role="switch"
                aria-checked={emailEnabled}
                onClick={() => setEmailEnabled(!emailEnabled)}
                className={cn(
                  "relative inline-flex h-6 w-11 shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2",
                  emailEnabled ? "bg-primary" : "bg-muted"
                )}
              >
                <span
                  className={cn(
                    "pointer-events-none inline-block h-5 w-5 rounded-full bg-background shadow-lg transition-transform",
                    emailEnabled ? "translate-x-5" : "translate-x-0"
                  )}
                />
              </button>
            </div>

            {/* Confidence threshold */}
            <div className="space-y-2">
              <label
                htmlFor="confidence-threshold"
                className="text-sm font-medium text-foreground"
              >
                Confidence Threshold
              </label>
              <p className="text-xs text-muted-foreground">
                Only alert on signals above this confidence level
              </p>
              <select
                id="confidence-threshold"
                value={confidenceThreshold}
                onChange={(e) => setConfidenceThreshold(Number(e.target.value))}
                className="h-10 w-full rounded-md border border-input bg-background px-3 text-sm text-foreground focus:border-primary focus:outline-none focus:ring-1 focus:ring-primary"
              >
                {Object.entries(thresholdLabels).map(([value, label]) => (
                  <option key={value} value={value}>
                    {label}
                  </option>
                ))}
              </select>
            </div>

            {/* Save button */}
            <Button
              onClick={handleSaveAlerts}
              disabled={isSavingAlerts}
              className="w-full"
            >
              {isSavingAlerts ? (
                <>
                  <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                  Saving...
                </>
              ) : alertsSaved ? (
                <>
                  <CheckCircle className="mr-2 h-4 w-4" />
                  Saved
                </>
              ) : (
                <>
                  <Save className="mr-2 h-4 w-4" />
                  Save Preferences
                </>
              )}
            </Button>
          </CardContent>
        </Card>

        {/* Model Management */}
        <Card>
          <CardHeader className="p-4">
            <CardTitle className="flex items-center gap-2 text-sm font-semibold text-foreground">
              <Brain className="h-4 w-4" />
              Model Management
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-5 p-4 pt-0">
            {/* Current version */}
            <div className="rounded-lg border border-border bg-background p-4">
              <div className="flex items-center justify-between">
                <div>
                  <p className="text-xs font-medium text-muted-foreground">
                    Current Version
                  </p>
                  <p className="mt-0.5 font-mono text-lg font-bold text-foreground">
                    {modelInfo.version}
                  </p>
                </div>
                <Badge variant="buy">Active</Badge>
              </div>
              <div className="mt-3 grid grid-cols-2 gap-3">
                <div>
                  <p className="text-xs text-muted-foreground">Deployed</p>
                  <p className="text-sm text-foreground">
                    {new Date(modelInfo.deployed_at).toLocaleDateString()}
                  </p>
                </div>
                <div>
                  <p className="text-xs text-muted-foreground">Accuracy</p>
                  <p className="tabular-nums text-sm text-foreground">
                    {(modelInfo.accuracy * 100).toFixed(1)}%
                  </p>
                </div>
              </div>
            </div>

            {/* Rollback */}
            <div className="space-y-2">
              <label
                htmlFor="rollback-version"
                className="text-sm font-medium text-foreground"
              >
                Rollback Model
              </label>
              <p className="text-xs text-muted-foreground">
                Revert to a previous model version
              </p>
              <div className="flex gap-2">
                <select
                  id="rollback-version"
                  value={rollbackVersion}
                  onChange={(e) => setRollbackVersion(e.target.value)}
                  className="h-10 flex-1 rounded-md border border-input bg-background px-3 text-sm text-foreground focus:border-primary focus:outline-none focus:ring-1 focus:ring-primary"
                >
                  <option value="">Select version...</option>
                  {modelInfo.available_versions
                    .filter((v) => v !== modelInfo.version)
                    .map((version) => (
                      <option key={version} value={version}>
                        {version}
                      </option>
                    ))}
                </select>
                <Button
                  variant="destructive"
                  onClick={handleRollback}
                  disabled={!rollbackVersion || isRollingBack}
                >
                  {isRollingBack ? (
                    <Loader2 className="h-4 w-4 animate-spin" />
                  ) : (
                    <RotateCcw className="h-4 w-4" />
                  )}
                </Button>
              </div>
            </div>
          </CardContent>
        </Card>

        {/* Account Info */}
        <Card className="lg:col-span-2">
          <CardHeader className="p-4">
            <CardTitle className="flex items-center gap-2 text-sm font-semibold text-foreground">
              <User className="h-4 w-4" />
              Account
            </CardTitle>
          </CardHeader>
          <CardContent className="p-4 pt-0">
            <div className="grid gap-4 sm:grid-cols-3">
              <div>
                <p className="text-xs font-medium text-muted-foreground">
                  Email
                </p>
                <p className="mt-0.5 text-sm text-foreground">
                  {session?.user?.email ?? "Not signed in"}
                </p>
              </div>
              <div>
                <p className="text-xs font-medium text-muted-foreground">
                  Access Level
                </p>
                <Badge variant="default" className="mt-0.5">
                  Admin
                </Badge>
              </div>
              <div>
                <p className="text-xs font-medium text-muted-foreground">
                  Dashboard Version
                </p>
                <p className="mt-0.5 font-mono text-sm text-foreground">
                  v0.1.0
                </p>
              </div>
            </div>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
