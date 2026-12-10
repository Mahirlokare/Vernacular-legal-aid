import type {
  ExtractedDateItem,
  ExtractedParagraph,
  StructuredSummary,
} from "./api";

export const SAMPLE_DOC_ID = "sample_consumer_judgment";

export const SAMPLE_PARAGRAPHS: ExtractedParagraph[] = [
  {
    document_id: SAMPLE_DOC_ID,
    page_number: 1,
    paragraph_id: "p_1_001",
    order_index: 0,
    original_text: "IN THE DISTRICT CONSUMER DISPUTES REDRESSAL COMMISSION, PUNE",
    extraction_method: "pymupdf",
    section_type: "case_details",
    section_heading: "IN THE DISTRICT CONSUMER DISPUTES REDRESSAL COMMISSION, PUNE",
  },
  {
    document_id: SAMPLE_DOC_ID,
    page_number: 1,
    paragraph_id: "p_1_002",
    order_index: 1,
    original_text: "Consumer Complaint No. CC/2025/412 — Date of Judgment: 15 November 2026",
    extraction_method: "pymupdf",
    section_type: "case_details",
    section_heading: "IN THE DISTRICT CONSUMER DISPUTES REDRESSAL COMMISSION, PUNE",
  },
  {
    document_id: SAMPLE_DOC_ID,
    page_number: 1,
    paragraph_id: "p_1_003",
    order_index: 2,
    original_text: "Ramesh Kulkarni, residing at Kothrud, Pune ... Complainant VERSUS Zenith Electronics Pvt. Ltd., Mumbai ... Opposite Party",
    extraction_method: "pymupdf",
    section_type: "case_details",
    section_heading: "BETWEEN",
  },
  {
    document_id: SAMPLE_DOC_ID,
    page_number: 1,
    paragraph_id: "p_1_004",
    order_index: 3,
    original_text:
      "1. The Complainant purchased a Zenith Inverter Refrigerator (Model ZR-320) from the Opposite Party on 10 March 2026 vide Invoice No. INV-88421 for Rs. 42,500/-.",
    extraction_method: "pymupdf",
    section_type: "facts",
    section_heading: "FACTS OF THE CASE",
  },
  {
    document_id: SAMPLE_DOC_ID,
    page_number: 1,
    paragraph_id: "p_1_005",
    order_index: 4,
    original_text:
      "2. Within twenty days of installation, on 30 March 2026, the compressor failed completely. Despite written complaints dated 02 April 2026 and 18 April 2026, the Opposite Party neither repaired nor replaced the defective appliance.",
    extraction_method: "pymupdf",
    section_type: "facts",
    section_heading: "FACTS OF THE CASE",
  },
  {
    document_id: SAMPLE_DOC_ID,
    page_number: 1,
    paragraph_id: "p_1_006",
    order_index: 5,
    original_text:
      "Whether selling a defective refrigerator and failing to honour the 2-year warranty constitutes deficiency in service and unfair trade practice under Section 2(7) and Section 35 of the Consumer Protection Act, 2019.",
    extraction_method: "pymupdf",
    section_type: "issues",
    section_heading: "LEGAL ISSUES",
  },
  {
    document_id: SAMPLE_DOC_ID,
    page_number: 2,
    paragraph_id: "p_2_001",
    order_index: 6,
    original_text:
      "The Commission examined Section 2(7), Section 34, Section 35, and Section 69 of the Consumer Protection Act, 2019.",
    extraction_method: "pymupdf",
    section_type: "relevant_laws",
    section_heading: "RELEVANT LAWS AND SECTIONS",
  },
  {
    document_id: SAMPLE_DOC_ID,
    page_number: 2,
    paragraph_id: "p_2_002",
    order_index: 7,
    original_text:
      "The burden of proving external voltage damage rested on the Opposite Party once the defect occurred within the warranty period. No technical report was filed on record. Therefore, deficiency in service is clearly established.",
    extraction_method: "pymupdf",
    section_type: "court_reasoning",
    section_heading: "COURT REASONING",
  },
  {
    document_id: SAMPLE_DOC_ID,
    page_number: 2,
    paragraph_id: "p_2_003",
    order_index: 8,
    original_text:
      "2. The Opposite Party is directed to refund Rs. 42,500/- with 9% per annum interest from 02 April 2026 and pay Rs. 10,000/- as compensation for mental agony plus Rs. 5,000/- toward litigation costs.",
    extraction_method: "pymupdf",
    section_type: "final_order",
    section_heading: "FINAL ORDER",
  },
  {
    document_id: SAMPLE_DOC_ID,
    page_number: 2,
    paragraph_id: "p_2_004",
    order_index: 9,
    original_text:
      "The Opposite Party must comply with this order and pay the awarded sum on or before 15 December 2026 (within 30 days from the date of this order). A compliance reporting hearing is scheduled for 12 January 2027.",
    extraction_method: "pymupdf",
    section_type: "important_dates",
    section_heading: "IMPORTANT DATES AND COMPLIANCE",
  },
];

export const SAMPLE_SUMMARY: StructuredSummary = {
  document_id: SAMPLE_DOC_ID,
  language: "en",
  sections: [
    {
      key: "document_identification",
      title: "1. Document Identification",
      content:
        "District Consumer Disputes Redressal Commission, Pune — Consumer Complaint No. CC/2025/412 (Ramesh Kulkarni vs. Zenith Electronics Pvt. Ltd.), decided on 15 November 2026.",
      citations: [
        {
          citation_id: "sample_cit_1",
          source_document: SAMPLE_DOC_ID,
          page_number: 1,
          paragraph_id: "p_1_001",
          section_reference: "case_details",
          original_source_text: SAMPLE_PARAGRAPHS[0].original_text,
          source_url: "",
          source_type: "user_document",
          relevance_score: 1,
        },
      ],
    },
    {
      key: "facts",
      title: "2. Facts of the Case",
      content:
        "Ramesh Kulkarni purchased a Zenith Inverter Refrigerator (Model ZR-320) on 10 March 2026 for Rs. 42,500/- (Invoice INV-88421). Its compressor failed on 30 March 2026, and Zenith Electronics failed to repair or replace it despite written complaints.",
      citations: [
        {
          citation_id: "sample_cit_2",
          source_document: SAMPLE_DOC_ID,
          page_number: 1,
          paragraph_id: "p_1_004",
          section_reference: "facts",
          original_source_text: SAMPLE_PARAGRAPHS[3].original_text,
          source_url: "",
          source_type: "user_document",
          relevance_score: 1,
        },
      ],
    },
    {
      key: "relevant_laws",
      title: "4. Relevant Laws and Sections",
      content:
        "Consumer Protection Act, 2019 — Sections 2(7) (definition of consumer), 34 (jurisdiction), 35 (filing complaints), and 69 (limitation).",
      citations: [
        {
          citation_id: "sample_cit_3",
          source_document: SAMPLE_DOC_ID,
          page_number: 2,
          paragraph_id: "p_2_001",
          section_reference: "relevant_laws",
          original_source_text: SAMPLE_PARAGRAPHS[6].original_text,
          source_url: "https://www.indiacode.nic.in",
          source_type: "user_document",
          relevance_score: 1,
        },
      ],
    },
    {
      key: "final_order",
      title: "7. Final Order or Decision",
      content:
        "The complaint is partly allowed. Zenith Electronics Pvt. Ltd. must refund Rs. 42,500/- with 9% annual interest from 02 April 2026, plus Rs. 10,000/- compensation for mental agony and Rs. 5,000/- litigation costs.",
      citations: [
        {
          citation_id: "sample_cit_4",
          source_document: SAMPLE_DOC_ID,
          page_number: 2,
          paragraph_id: "p_2_003",
          section_reference: "final_order",
          original_source_text: SAMPLE_PARAGRAPHS[8].original_text,
          source_url: "",
          source_type: "user_document",
          relevance_score: 1,
        },
      ],
    },
    {
      key: "important_dates",
      title: "8. Important Dates",
      content:
        "Payment compliance deadline: on or before 15 December 2026 (within 30 days of order). Compliance reporting hearing: 12 January 2027.",
      citations: [
        {
          citation_id: "sample_cit_5",
          source_document: SAMPLE_DOC_ID,
          page_number: 2,
          paragraph_id: "p_2_004",
          section_reference: "important_dates",
          original_source_text: SAMPLE_PARAGRAPHS[9].original_text,
          source_url: "",
          source_type: "user_document",
          relevance_score: 1,
        },
      ],
    },
  ],
  uncertainties_and_missing_info: [
    "Sample Fixture Mode: Showing synthetic test judgment (CC/2025/412). Upload your own PDF with the FastAPI backend running to analyze real case documents.",
  ],
  disclaimer: {
    items: [
      "Provides general informational assistance grounded in the document.",
      "AI simplifications may contain errors.",
      "Not a substitute for a qualified lawyer.",
      "Verify all deadlines independently.",
      "Seek professional legal help for urgent matters.",
    ],
    referral_name: "NALSA / DLSA",
    referral_helpline: "15100",
    referral_url: "https://nalsa.gov.in",
  },
};

export const SAMPLE_DEADLINES: ExtractedDateItem[] = [
  {
    date_id: "dt_sample_1",
    document_id: SAMPLE_DOC_ID,
    original_expression: "15 December 2026",
    normalized_date: "2026-12-15",
    category: "explicit_deadline",
    associated_event: "Opposite Party must pay the awarded refund, compensation, and costs",
    surrounding_sentence: SAMPLE_PARAGRAPHS[9].original_text,
    page_number: 2,
    paragraph_id: "p_2_004",
    reason: "Document explicitly directs compliance or payment on or before this date.",
    requires_external_verification: false,
  },
  {
    date_id: "dt_sample_2",
    document_id: SAMPLE_DOC_ID,
    original_expression: "12 January 2027",
    normalized_date: "2027-01-12",
    category: "future_hearing_date",
    associated_event: "Compliance reporting hearing scheduled before District Commission",
    surrounding_sentence: "A compliance reporting hearing is scheduled for 12 January 2027.",
    page_number: 2,
    paragraph_id: "p_2_004",
    reason: "Sentence indicates a scheduled future compliance hearing.",
    requires_external_verification: false,
  },
  {
    date_id: "dt_sample_3",
    document_id: SAMPLE_DOC_ID,
    original_expression: "10 March 2026",
    normalized_date: "2026-03-10",
    category: "past_date",
    associated_event: "Date of purchase of Zenith Inverter Refrigerator",
    surrounding_sentence: SAMPLE_PARAGRAPHS[3].original_text,
    page_number: 1,
    paragraph_id: "p_1_004",
    reason: "Historical transaction date mentioned in the case facts.",
    requires_external_verification: false,
  },
];

export const SAMPLE_COMPLAINT_FACTS: Record<string, string> = {
  commission_level: "district",
  district_or_state_name: "Pune",
  complainant_name: "Ramesh Kulkarni",
  complainant_address: "Kothrud, Pune, Maharashtra",
  opposite_party_name: "Zenith Electronics Pvt. Ltd.",
  opposite_party_address: "Mumbai, Maharashtra",
  product_or_service: "Zenith Inverter Refrigerator (Model ZR-320)",
  purchase_date: "10 March 2026",
  amount_paid_inr: "42,500",
  invoice_or_receipt_no: "INV-88421",
  cause_of_action_date: "30 March 2026",
};
