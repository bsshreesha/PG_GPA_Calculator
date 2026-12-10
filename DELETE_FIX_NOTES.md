# Subject mapping delete fix

The subject mapping page had duplicate `deleteSubjectModal` and `deleteSubjectForm` IDs because modal markup had accidentally been placed inside the page title and heading template blocks. That produced invalid markup and caused Bootstrap/JavaScript to target the wrong modal instance.

This update:
- Keeps the title and heading blocks as plain text only.
- Renders exactly one edit modal and one delete modal in the page content.
- Binds the delete modal to the clicked row's same-origin `/admin/subjects/<id>/delete` URL.
- Prevents submission if a valid row URL has not been assigned.
- Keeps the session CSRF token in the delete form.
- Deletes elective selections, the matching branch/curriculum/semester marks, and the catalogue row inside one SQLite transaction.
- Rolls back the transaction if a database constraint or SQL error occurs and displays a useful flash message.

The delete confirmation explicitly warns that marks and elective selections for that mapped subject will also be removed. Back up `portal.db` before using the delete action.
