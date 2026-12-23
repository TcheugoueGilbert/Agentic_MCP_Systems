const L = require("./lib");
const A = require("./report_a")(), B = require("./report_b")();
const cover = L.cover("Agentic MCP Systems", "Design, Security and Resilience - Technical Report",
  [["Audience", "Engineering, security and platform teams"], ["Version", "1.0"], ["Date", "24 November 2026"],
   ["Repository", "agentic-mcp-security (Python 3.10+, MIT)"], ["Companion documents", "README.md, User_Guide.docx, blog_post_medium.md"]]);
L.build("Agentic MCP Systems - Technical Report", "", [...cover, ...A, ...B], __dirname + "/Technical_Report.docx", "Agentic MCP Systems - Technical Report")
  .then(() => console.log("report written"));
