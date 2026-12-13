"use client";

import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api, DocumentStatusItem, ensureSessionToken } from "./api";

interface AppContextValue {
  language: string;
  setLanguage: (lang: string) => void;
  activeDocId: string | null;
  setActiveDocId: (id: string | null) => void;
  documents: DocumentStatusItem[];
  refreshDocuments: () => Promise<void>;
  sessionReady: boolean;
}

const AppContext = createContext<AppContextValue | undefined>(undefined);

export function AppProvider({ children }: { children: React.ReactNode }) {
  const [language, setLanguageState] = useState<string>("en");
  const [activeDocId, setActiveDocIdState] = useState<string | null>(null);
  const [documents, setDocuments] = useState<DocumentStatusItem[]>([]);
  const [sessionReady, setSessionReady] = useState<boolean>(false);

  const setLanguage = (lang: string) => {
    setLanguageState(lang);
    if (typeof window !== "undefined") {
      window.localStorage.setItem("nyayasetu_lang", lang);
    }
  };

  const setActiveDocId = (id: string | null) => {
    setActiveDocIdState(id);
    if (typeof window !== "undefined") {
      if (id) window.localStorage.setItem("nyayasetu_active_doc", id);
      else window.localStorage.removeItem("nyayasetu_active_doc");
    }
  };

  const refreshDocuments = useCallback(async () => {
    try {
      const list = await api.listDocuments();
      setDocuments(list);
      if (list.length > 0 && !activeDocId) {
        const readyDoc = list.find((d) => d.status === "ready");
        if (readyDoc) setActiveDocId(readyDoc.document_id);
      }
    } catch {
      // Backend might not be started during static rendering
    }
  }, [activeDocId]);

  useEffect(() => {
    if (typeof window !== "undefined") {
      const savedLang = window.localStorage.getItem("nyayasetu_lang");
      if (savedLang) setLanguageState(savedLang);
      const savedDoc = window.localStorage.getItem("nyayasetu_active_doc");
      if (savedDoc) setActiveDocIdState(savedDoc);
    }
    ensureSessionToken()
      .then(() => setSessionReady(true))
      .catch(() => setSessionReady(true))
      .finally(() => {
        refreshDocuments();
      });
  }, [refreshDocuments]);

  return (
    <AppContext.Provider
      value={{
        language,
        setLanguage,
        activeDocId,
        setActiveDocId,
        documents,
        refreshDocuments,
        sessionReady,
      }}
    >
      {children}
    </AppContext.Provider>
  );
}

export function useAppContext() {
  const ctx = useContext(AppContext);
  if (!ctx) throw new Error("useAppContext must be used inside AppProvider");
  return ctx;
}
