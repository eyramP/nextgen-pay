# 07: Send in business papers

**What to build:** An owner sends the registration number, TIN and certificate, and sees that they are
being checked. Compliance can open them.

**Blocked by:** 04 Pause a shop, and let it continue with a second person.

**Status:** ready-for-agent

- [ ] Only the owner sends papers, one set at a time. An individual who registered later may too. Home
  reminds a business that hasn't
- [ ] The certificate is a JPG, PNG or PDF of up to 5 MB. What it is comes from its content, not its
  name, and a wrong kind or size is explained in plain words
- [ ] The file is encrypted before it is stored, in our database, in the same commit as the record
- [ ] It is on To do for compliance and admins, who open it. Other roles see only that a business is
  being checked
- [ ] Opening a file is saved in the log first. The browser is told not to keep it or run anything in
  it
- [ ] The numbers and the file are never in logs, addresses or replies to people who may not see them
- [ ] The unused Cloudinary code, package and settings are removed
- [ ] Sending works on a phone, and a lost connection doesn't send it twice
