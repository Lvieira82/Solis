// Comportamentos progressivos da interface. A validação principal ocorre no Django.
document.addEventListener("DOMContentLoaded", () => {
  const tipo = document.getElementById("id_tipo");
  const descricao = document.getElementById("id_descricao");
  if (tipo && descricao) {
    const atualizar = () => {
      if (tipo.value === "outras") {
        descricao.placeholder = "Descreva detalhadamente a solicitação que não está nas opções padronizadas...";
        descricao.required = true;
      } else {
        descricao.placeholder = "Informe os dados e a justificativa da solicitação...";
        descricao.required = true;
      }
    };
    tipo.addEventListener("change", atualizar);
    atualizar();
  }
});
